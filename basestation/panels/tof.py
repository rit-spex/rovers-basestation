# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : tof.py
# purpose       : 4x4 time-of-flight distance grid panel
# created on    : 12/13/2026
# ------------------------------------------------------------------
"""4x4 ToF sensor grid colored from blue (0 in) to red (25.4 in).

The rover is expected to publish sixteen distance fields.  The canonical
names are ``tof_1`` ... ``tof_16``; common alternates such as
``tof_distance_1`` or a ``tof`` list are accepted as well so the panel can
be wired up before the final rover message name is settled.
"""

import colorsys

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:  # headless machine
    tk = None
    ttk = None

TOF_ROWS = 4
TOF_COLUMNS = 4
TOF_COUNT = TOF_ROWS * TOF_COLUMNS
TOF_MIN_INCHES = 0.0
TOF_MAX_INCHES = 25.4
TOF_MISSING_BG = "#3a3f46"
TOF_MISSING_FG = "#d8dee9"
TOF_KEYS = tuple(f"tof_{number}" for number in range(1, TOF_COUNT + 1))


def _tof_aliases(index: int) -> tuple[str, ...]:
    return (
        f"tof_{index}",
        f"tof_distance_{index}",
        f"tof_{index}_in",
        f"tof_{index}_inches",
        f"tof_in_{index}",
        f"tof_distance_{index}_in",
    )


def tof_distance(telemetry: dict, index: int):
    """Distance in inches for sensor ``index`` (1-based), or ``None``.

    Accepts the canonical per-sensor keys plus a ``tof``/``tof_values``
    list so the UI does not depend on one exact rover-side spelling.
    """
    for key in _tof_aliases(index):
        value = telemetry.get(key)
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                return None
    for bundle_key in ("tof", "tof_values"):
        bundle = telemetry.get(bundle_key)
        if isinstance(bundle, (list, tuple)) and len(bundle) >= index:
            try:
                return float(bundle[index - 1])
            except (TypeError, ValueError):
                return None
    return None


def tof_ready(telemetry: dict) -> bool:
    """True once at least one ToF distance has been received."""
    return any(tof_distance(telemetry, index) is not None
               for index in range(1, TOF_COUNT + 1))


def tof_ratio(distance) -> float:
    """Clamp a distance into the 0 -> 25.4 inch color scale."""
    span = TOF_MAX_INCHES - TOF_MIN_INCHES
    try:
        ratio = (float(distance) - TOF_MIN_INCHES) / span
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, ratio))


def tof_rgb(distance) -> tuple[float, float, float]:
    """RGB for a distance: blue at 0 in, red at 25.4 in."""
    # Hue 240 deg (blue) -> 0 deg (red), passing through cyan/green/yellow.
    hue = (240.0 * (1.0 - tof_ratio(distance))) / 360.0
    return colorsys.hsv_to_rgb(hue, 0.85, 0.95)


def tof_color(distance) -> str:
    """Hex fill color for one ToF cell."""
    red, green, blue = tof_rgb(distance)
    return "#{:02x}{:02x}{:02x}".format(
        round(red * 255), round(green * 255), round(blue * 255))


def tof_text_color(distance) -> str:
    """Black or white text, whichever stays readable on the cell color."""
    red, green, blue = tof_rgb(distance)
    luminance = 0.299 * red + 0.587 * green + 0.114 * blue
    return "#111111" if luminance > 0.58 else "#ffffff"


class TofPanel:
    """Right-hand panel holding the colored 4x4 ToF distance grid."""

    key = "tof"
    title = "ToF Sensor Grid"

    def __init__(self, parent):
        self.frame = ttk.LabelFrame(parent, text=self.title, padding=6)
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(1, weight=1)

        legend = ttk.Frame(self.frame)
        legend.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        legend.columnconfigure(1, weight=1)
        ttk.Label(legend, text=f"{TOF_MIN_INCHES:.1f} in").grid(
            row=0, column=0, sticky="w")
        gradient = tk.Canvas(legend, height=14, highlightthickness=0,
                             borderwidth=0)
        gradient.grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Label(legend, text=f"{TOF_MAX_INCHES:.1f} in").grid(
            row=0, column=2, sticky="e")
        gradient.bind("<Configure>", self._draw_gradient)

        grid = ttk.Frame(self.frame)
        grid.grid(row=1, column=0, sticky="nsew")
        for column in range(TOF_COLUMNS):
            grid.columnconfigure(column, weight=1, uniform="tof")
        for row in range(TOF_ROWS):
            grid.rowconfigure(row, weight=1, uniform="tof")

        self._cells = {}
        for number in range(1, TOF_COUNT + 1):
            row, column = divmod(number - 1, TOF_COLUMNS)
            label = tk.Label(
                grid, text=f"#{number}\n- in", background=TOF_MISSING_BG,
                foreground=TOF_MISSING_FG, relief="ridge", borderwidth=1,
                font=("Arial", 11, "bold"), padx=4, pady=6)
            label.grid(row=row, column=column, sticky="nsew", padx=2, pady=2)
            self._cells[number] = label
        self._last_state = None

    def _draw_gradient(self, event=None):
        """Paint the blue-to-red scale bar."""
        canvas = event.widget if event is not None else None
        if canvas is None:
            return
        width = max(1, canvas.winfo_width())
        height = max(1, canvas.winfo_height())
        canvas.delete("all")
        for x in range(width):
            distance = TOF_MIN_INCHES + (
                (TOF_MAX_INCHES - TOF_MIN_INCHES) * x / max(1, width - 1))
            canvas.create_line(x, 0, x, height, fill=tof_color(distance))

    def update(self, telemetry, snap=None):
        values = tuple(tof_distance(telemetry, number)
                       for number in range(1, TOF_COUNT + 1))
        if values == self._last_state:
            return
        self._last_state = values
        for number, value in enumerate(values, start=1):
            cell = self._cells[number]
            if value is None:
                cell.config(text=f"#{number}\n- in",
                            background=TOF_MISSING_BG,
                            foreground=TOF_MISSING_FG)
            else:
                cell.config(text=f"#{number}\n{value:.1f} in",
                            background=tof_color(value),
                            foreground=tof_text_color(value))

    def reset(self):
        self._last_state = None
        self.update({})
