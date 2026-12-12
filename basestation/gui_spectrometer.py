# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : gui_spectrometer.py
# purpose       : Spectrometer tab: line plot plus the three strongest
#                 local maxima readouts
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Spectrometer display.

The rover sends one downsampled sweep in the ``spectrum`` message:
``start_nm``/``step_nm`` describe the wavelength axis and ``counts_<i>``
hold the 0-255 intensity samples.  The tab plots that sweep and ranks the
interior local maxima by height, which keeps a broad bright background
from crowding out real peaks the way an absolute-maximum search would.
"""

import math

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:
    tk = None
    ttk = None

from basestation.protocol import CONSTANTS

PLOT_BACKGROUND = "#101418"
PLOT_GRID = "#2a3340"
PLOT_AXIS = "#7a8694"
PLOT_LINE = "#3fa7ff"
PLOT_FILL = "#17324a"
PLOT_TEXT = "#d8dee9"
PEAK_COLORS = ("#e5a50a", "#c0c0c0", "#cd7f32")
TOP_PEAKS = len(PEAK_COLORS)

_SIGNALS = CONSTANTS.PROTOCOL_DEFINITION["messages"]["spectrum"]["signals"]
COUNT_SIGNALS = tuple(sorted(
    (name for name in _SIGNALS if name.startswith("counts_")),
    key=lambda name: int(name.rsplit("_", 1)[1])))


def spectrum_from_telemetry(telemetry: dict):
    """Return ``(wavelengths, counts)`` from a telemetry snapshot.

    ``None`` means the rover has not sent a complete spectrum yet.  The
    protocol defaults every field to zero, so presence of the metadata and
    count signals is what distinguishes "no sweep" from a dark sweep.
    """
    if not telemetry:
        return None
    start = telemetry.get("start_nm")
    step = telemetry.get("step_nm")
    if start is None or step is None:
        return None
    try:
        start = float(start)
        step = float(step)
        counts = [float(telemetry[name]) for name in COUNT_SIGNALS]
    except (KeyError, TypeError, ValueError):
        return None
    if step <= 0:
        return None
    wavelengths = [start + index * step for index in range(len(counts))]
    return wavelengths, counts


def local_maxima(counts, limit: int = TOP_PEAKS) -> list[int]:
    """Indices of the tallest interior local maxima, highest first.

    A peak must be strictly taller than its left neighbour and at least as
    tall as its right neighbour, so a flat top is reported once.  Zero is
    treated as empty rather than a peak, which keeps an all-dark sweep from
    producing a readout.
    """
    peaks = []
    for index in range(1, max(1, len(counts) - 1)):
        value = counts[index]
        if value <= 0:
            continue
        if value > counts[index - 1] and value >= counts[index + 1]:
            peaks.append(index)
    peaks.sort(key=lambda index: (-counts[index], index))
    return peaks[:limit]


def nice_ticks(low: float, high: float, count: int = 6) -> list[float]:
    """Round axis ticks to 1/2/5 times a power of ten."""
    if not math.isfinite(low) or not math.isfinite(high):
        return []
    if high <= low:
        return [low]
    span = high - low
    raw_step = span / max(1, count)
    magnitude = 10.0 ** math.floor(math.log10(raw_step))
    residual = raw_step / magnitude
    if residual <= 1.5:
        step = magnitude
    elif residual <= 3.5:
        step = 2.0 * magnitude
    elif residual <= 7.5:
        step = 5.0 * magnitude
    else:
        step = 10.0 * magnitude

    tick = math.ceil(low / step) * step
    ticks = []
    while tick <= high + step * 1e-9:
        ticks.append(round(tick, 10))
        tick += step
    return ticks


class SpectrometerPage:
    """Notebook tab containing the spectrum plot and peak readouts."""

    def __init__(self, parent):
        self.frame = ttk.Frame(parent, padding=12)
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(2, weight=1)

        header = ttk.Frame(self.frame)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(
            header, text="Spectrometer", font=("Arial", 16, "bold"),
        ).grid(row=0, column=0, sticky="w")
        self._status = ttk.Label(header, text="Waiting for spectrum telemetry")
        self._status.grid(row=0, column=1, sticky="e")

        self._readouts = []
        readouts = ttk.Frame(self.frame)
        readouts.grid(row=1, column=0, sticky="ew", pady=(10, 8))
        for column in range(TOP_PEAKS):
            readouts.columnconfigure(column, weight=1, uniform="peaks")
            box = tk.Frame(
                readouts, background=PLOT_BACKGROUND,
                highlightbackground=PLOT_GRID, highlightthickness=2,
                padx=10, pady=6)
            box.grid(row=0, column=column, sticky="ew",
                     padx=(0 if column == 0 else 6, 0))
            tk.Label(
                box, text=f"#{column + 1}", background=PLOT_BACKGROUND,
                foreground=PEAK_COLORS[column], font=("Arial", 10, "bold"),
            ).pack(anchor="w")
            wavelength = tk.Label(
                box, text="-", background=PLOT_BACKGROUND,
                foreground=PLOT_TEXT, font=("Arial", 20, "bold"),
            )
            wavelength.pack(anchor="w")
            counts = tk.Label(
                box, text="", background=PLOT_BACKGROUND,
                foreground=PLOT_AXIS, font=("Arial", 9),
            )
            counts.pack(anchor="w")
            self._readouts.append((box, wavelength, counts))

        self._canvas = tk.Canvas(
            self.frame, background=PLOT_BACKGROUND, highlightthickness=0,
            height=360)
        self._canvas.grid(row=2, column=0, sticky="nsew")
        self._canvas.bind("<Configure>", self._on_resize)

        self._bundle = None
        self._dirty = True
        self._last_signature = None

    # ------------------------------------------------------------------
    # Data flow
    # ------------------------------------------------------------------

    def update(self, telemetry: dict):
        """Accept the latest telemetry snapshot from the display refresh."""
        bundle = spectrum_from_telemetry(telemetry)
        if bundle is None:
            self.clear()
            return
        signature = (tuple(bundle[0]), tuple(bundle[1]))
        if signature != self._last_signature:
            self._bundle = bundle
            self._last_signature = signature
            self._dirty = True
        if self.frame.winfo_ismapped():
            self._render()

    def clear(self):
        """Return the page to its waiting state (no/stale telemetry)."""
        if self._bundle is not None or self._status.cget("text") != (
                "Waiting for spectrum telemetry"):
            self._bundle = None
            self._last_signature = None
            self._dirty = True
        self._set_readouts([])
        self._status.config(text="Waiting for spectrum telemetry")
        if self.frame.winfo_ismapped():
            self._render()

    def refresh(self):
        """Redraw after the tab becomes visible again."""
        self._render(force=True)

    def _on_resize(self, _event):
        self._render(force=True)

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------

    def _render(self, force: bool = False):
        if tk is None:
            return
        if not force and not self._dirty:
            return
        self._dirty = False

        canvas = self._canvas
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        canvas.delete("all")
        if width < 120 or height < 100:
            return
        if self._bundle is None:
            self._set_readouts([])
            self._status.config(text="Waiting for spectrum telemetry")
            canvas.create_text(
                width / 2, height / 2, text="Waiting for spectrum telemetry",
                fill=PLOT_AXIS, font=("Arial", 12))
            return

        wavelengths, counts = self._bundle
        peaks = local_maxima(counts)
        self._set_readouts([(wavelengths[index], counts[index])
                            for index in peaks])
        self._status.config(
            text=(f"{wavelengths[0]:.0f}-{wavelengths[-1]:.0f} nm  |  "
                  f"{len(counts)} points"))

        left, right = 68, width - 22
        top, bottom = 24, height - 46
        if right <= left or bottom <= top:
            return
        x_low, x_high = wavelengths[0], wavelengths[-1]
        if x_high <= x_low:
            x_low, x_high = x_low - 1.0, x_high + 1.0
        y_low = 0.0
        y_high = max(max(counts), 1.0)
        y_high *= 1.08

        def x_pixel(wavelength):
            return left + (wavelength - x_low) / (x_high - x_low) * (
                right - left)

        def y_pixel(value):
            return bottom - (value - y_low) / (y_high - y_low) * (
                bottom - top)

        y_ticks = nice_ticks(y_low, y_high, 5)
        for value in y_ticks:
            y = y_pixel(value)
            canvas.create_line(left, y, right, y, fill=PLOT_GRID)
            canvas.create_text(left - 8, y, text=f"{value:.0f}",
                               anchor="e", fill=PLOT_AXIS,
                               font=("Arial", 8))
        for value in nice_ticks(x_low, x_high, 7):
            x = x_pixel(value)
            canvas.create_line(x, top, x, bottom, fill=PLOT_GRID)
            canvas.create_text(x, bottom + 14, text=f"{value:.0f}",
                               anchor="n", fill=PLOT_AXIS,
                               font=("Arial", 8))

        canvas.create_line(left, top, left, bottom, fill=PLOT_AXIS)
        canvas.create_line(left, bottom, right, bottom, fill=PLOT_AXIS)
        canvas.create_text((left + right) / 2, height - 14,
                           text="wavelength (nm)", fill=PLOT_TEXT,
                           font=("Arial", 9))
        canvas.create_text(14, (top + bottom) / 2, text="intensity",
                           fill=PLOT_TEXT, font=("Arial", 9), angle=90)

        points = [(x_pixel(wavelength), y_pixel(value))
                  for wavelength, value in zip(wavelengths, counts)]
        canvas.create_polygon(
            *[coordinate for point in points for coordinate in point],
            right, bottom, left, bottom, fill=PLOT_FILL, outline="")
        canvas.create_line(
            *[coordinate for point in points for coordinate in point],
            fill=PLOT_LINE, width=2, smooth=False)

        for rank, index in enumerate(peaks):
            x = x_pixel(wavelengths[index])
            y = y_pixel(counts[index])
            color = PEAK_COLORS[rank]
            canvas.create_line(x, y, x, bottom, fill=color, dash=(2, 4))
            canvas.create_oval(x - 5, y - 5, x + 5, y + 5,
                               fill=color, outline=PLOT_BACKGROUND)
            label_y = y - 12 if y - 12 > top + 8 else y + 14
            canvas.create_text(x, label_y, text=f"#{rank + 1}",
                               fill=color, font=("Arial", 9, "bold"))

    def _set_readouts(self, peaks):
        for rank, (box, wavelength, counts) in enumerate(self._readouts):
            if rank < len(peaks):
                nm, value = peaks[rank]
                box.config(highlightbackground=PEAK_COLORS[rank])
                wavelength.config(text=f"{nm:.1f} nm")
                counts.config(text=f"{value:.0f} counts")
            else:
                box.config(highlightbackground=PLOT_GRID)
                wavelength.config(text="-")
                counts.config(text="")
