# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : spectrometer_page.py
# purpose       : Spectrometer page: summary panel beside the plot
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Spectrometer page composed of the summary panel and the spectrum plot."""

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:
    tk = None
    ttk = None

from basestation.panels.spectrometer import SpectrometerPanel
from basestation.panels.spectrum_data import (
    local_maxima, nice_ticks, spectrum_from_telemetry, wavelength_to_color)


PLOT_BACKGROUND = "#101418"
PLOT_GRID = "#2a3340"
PLOT_AXIS = "#7a8694"
PLOT_LINE = "#3fa7ff"
PLOT_TEXT = "#d8dee9"
PEAK_COLORS = ("#e5a50a", "#c0c0c0", "#cd7f32")


class SpectrometerPage:
    """Spectrometer tab: summary panel beside the spectrum plot."""

    def __init__(self, parent):
        self.frame = ttk.Frame(parent, padding=12)
        self.frame.columnconfigure(0, weight=1, uniform="spectrometer")
        self.frame.columnconfigure(1, weight=2, uniform="spectrometer")
        self.frame.rowconfigure(1, weight=1)

        header = ttk.Frame(self.frame)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(
            header, text="Spectrometer", font=("Arial", 16, "bold"),
        ).grid(row=0, column=0, sticky="w")
        self._status = ttk.Label(header, text="Waiting for spectrum telemetry")
        self._status.grid(row=0, column=1, sticky="e")

        self.spectrometer_panel = SpectrometerPanel(self.frame)
        self.spectrometer_panel.frame.grid(
            row=1, column=0, sticky="nsew", padx=(0, 8), pady=(10, 0))

        plot = ttk.LabelFrame(self.frame, text="Spectrum", padding=6)
        plot.grid(row=1, column=1, sticky="nsew", pady=(10, 0))
        plot.columnconfigure(0, weight=1)
        plot.rowconfigure(0, weight=1)
        self._canvas = tk.Canvas(
            plot, background=PLOT_BACKGROUND, highlightthickness=0,
            height=360)
        self._canvas.grid(row=0, column=0, sticky="nsew")
        self._canvas.bind("<Configure>", self._on_resize)

        self._bundle = None
        self._dirty = True
        self._last_signature = None

    # ------------------------------------------------------------------
    # Data flow
    # ------------------------------------------------------------------

    def update(self, telemetry: dict):
        """Accept the latest telemetry snapshot from the display refresh."""
        self.spectrometer_panel.update(telemetry, {})
        bundle = spectrum_from_telemetry(telemetry)
        if bundle is None:
            self._bundle = None
            self._last_signature = None
            self._dirty = True
        else:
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
        self.spectrometer_panel.reset()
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
            self._status.config(text="Waiting for spectrum telemetry")
            canvas.create_text(
                width / 2, height / 2, text="Waiting for spectrum telemetry",
                fill=PLOT_AXIS, font=("Arial", 12))
            return

        wavelengths, counts = self._bundle
        peaks = local_maxima(counts)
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
        for index in range(len(points) - 1):
            x0, y0 = points[index]
            x1, y1 = points[index + 1]
            if y0 >= bottom and y1 >= bottom:
                continue
            color = wavelength_to_color(
                (wavelengths[index] + wavelengths[index + 1]) / 2)
            canvas.create_polygon(
                x0, bottom, x0, y0, x1, y1, x1, bottom,
                fill=color, outline=color)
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
