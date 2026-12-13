# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : status.py
# purpose       : main status sidebar: rover state, speed, control mode
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Main status sidebar for the Basestation tab.

This panel owns the indicator boxes, drive-speed readout, control-mode
readout, and the comm/updates labels.  It reports the derived rover status
back to the display so the tab-strip pill can mirror it.
"""

try:
    import tkinter as tk
    from tkinter import ttk
except ImportError:  # headless machine
    tk = None
    ttk = None

from basestation.protocol import CONSTANTS

SIDEBAR_WIDTH = 200
INDICATOR_SIZE = 25
STATUS_INDICATOR_RIGHT_PAD = 10

RED, GREEN, BLUE, GRAY = "#a51d2d", "#26a269", "#1c71d8", "#333"
YELLOW = "#e5a50a"

STATUS_NOT_CONNECTED = "Not Connected"
STATUS_ESTOPPED = "E-Stopped"
STATUS_READY = "Ready"


def rover_status_style(telemetry: dict) -> tuple[str, str]:
    """Return the Rover Status label and indicator colour.

    Not Connected (red) covers both "no packet yet" and stale telemetry.
    E-Stopped (yellow) is a live rover reporting its E-STOP latch.  Ready
    (green) is a live rover with the E-STOP clear.
    """
    if "rover_estop" not in telemetry:
        return STATUS_NOT_CONNECTED, RED
    if telemetry["rover_estop"]:
        return STATUS_ESTOPPED, YELLOW
    return STATUS_READY, GREEN


def auto_mode_labels():
    """Auto-state value -> sidebar label.

    Newer protocol revisions drop the mode names, so fall back to the
    numeric range when the protocol only publishes min/max.
    """
    states = CONSTANTS.AUTO_STATE
    names = getattr(states, "NAME_BY_VALUE", None)
    if names:
        return {value: name.removeprefix("auto_").capitalize()
                for value, name in names.items()}
    return {value: str(value) for value in range(states.MIN, states.MAX + 1)}


class StatusPanel:
    """Sidebar with rover indicators, drive speed, and control mode."""

    key = "status"
    title = "Status"

    def __init__(self, parent):
        self.frame = ttk.Frame(parent, padding=4, width=SIDEBAR_WIDTH)
        self.frame.grid(row=0, column=0, sticky="ns")
        self.frame.grid_propagate(False)

        self.drive_speeds = tuple(
            range(CONSTANTS.DRIVE_SPEED.MIN,
                  CONSTANTS.DRIVE_SPEED.MAX + 1,
                  CONSTANTS.DRIVE_SPEED.INCREMENT))
        self.auto_modes = auto_mode_labels()

        self._indicators = {}
        self._indicator_labels = {}
        row = 0
        for name, with_label in (("Rover Status", True),
                                 ("Arm Toggle", False),
                                 ("Life Toggle", False), ("Reverse", False)):
            row = self._add_indicator(row, name, with_label)
        # Before the first telemetry packet there is no rover connection to
        # report; show that explicitly instead of a bare red box.
        self._indicator_labels["Rover Status"].config(
            text=STATUS_NOT_CONNECTED)

        speeds = [(percent, f"{percent}%") for percent in self.drive_speeds]
        row, self.speed_boxes = self._add_bar(
            row, "Drive Speed", speeds, INDICATOR_SIZE // 2)
        row, self.mode_boxes = self._add_bar(
            row, "Control Mode", list(self.auto_modes.items()), INDICATOR_SIZE)

        self.comm_label = ttk.Label(
            self.frame, text="-", justify="left")
        self.comm_label.grid(row=row, column=0, sticky="w")
        self.updates_label = ttk.Label(self.frame, text="Updates: 0")
        self.updates_label.grid(row=row + 1, column=0, sticky="w")

    # ------------------------------------------------------------------
    # Display API
    # ------------------------------------------------------------------

    def update(self, telemetry, snap):
        """Refresh the sidebar and return ``(status_text, status_color)``."""
        for percent, box in self.speed_boxes.items():
            box.config(
                background=BLUE if percent <= snap["drive_speed"] else GRAY)
        self._set_indicator("Reverse", snap.get("reverse"))

        confirmed_mode = telemetry.get("control_mode")
        for value, box in self.mode_boxes.items():
            color = GRAY
            if value == confirmed_mode:
                color = GREEN
            elif value == snap["auto_state"]:
                color = BLUE
            box.config(background=color)

        self._set_indicator("Arm Toggle", telemetry.get("arm_enabled"))
        self._set_indicator("Life Toggle", telemetry.get("life_enabled"))

        status_text, status_color = rover_status_style(telemetry)
        self._indicators["Rover Status"].config(background=status_color)
        self._indicator_labels["Rover Status"].config(text=status_text)

        mode = " (SIMULATION)" if snap.get("simulation") else ""
        self.comm_label.config(text=f"Connected{mode}")
        self.updates_label.config(text=f"Updates: {snap.get('updates', 0)}")
        return status_text, status_color

    def reset(self):
        """Clear the sidebar and return the disconnected status style."""
        for box in self._indicators.values():
            box.config(background=RED)
        for label in self._indicator_labels.values():
            label.config(text="")
        status_text, status_color = rover_status_style({})
        self._indicators["Rover Status"].config(background=status_color)
        self._indicator_labels["Rover Status"].config(text=status_text)
        for boxes in (self.speed_boxes, self.mode_boxes):
            for box in boxes.values():
                box.config(background=GRAY)
        self.comm_label.config(text="-")
        self.updates_label.config(text="Updates: 0")
        return status_text, status_color

    # ------------------------------------------------------------------
    # Widget construction
    # ------------------------------------------------------------------

    def _add_indicator(self, row, name, with_label):
        frame = ttk.Frame(self.frame)
        frame.grid(row=row, column=0, sticky="ew", pady=1)
        frame.columnconfigure(0, weight=1)
        ttk.Label(frame, text=name, font=("Arial", 11, "bold")).grid(
            row=0, column=0, sticky="w")
        box = tk.Frame(frame, width=INDICATOR_SIZE, height=INDICATOR_SIZE,
                       background=RED, highlightthickness=1,
                       highlightbackground=GRAY)
        box.grid(row=0, column=1, sticky="e",
                 padx=(8, STATUS_INDICATOR_RIGHT_PAD))
        box.grid_propagate(False)
        self._indicators[name] = box
        if with_label:
            label = ttk.Label(frame, text="", font=("Arial", 9))
            label.grid(row=1, column=0, columnspan=2, sticky="w")
            self._indicator_labels[name] = label
        ttk.Separator(self.frame).grid(row=row + 1, column=0,
                                        sticky="ew", pady=2)
        return row + 2

    def _add_bar(self, row, title, choices, height):
        ttk.Label(self.frame, text=title, font=("Arial", 11, "bold")).grid(
            row=row, column=0, sticky="w", pady=(2, 0))
        bar = ttk.Frame(self.frame)
        bar.grid(row=row + 1, column=0, sticky="w", pady=(2, 0))
        boxes = {}
        for column, (value, label) in enumerate(choices):
            boxes[value] = self._add_choice(bar, column, label, height)
        ttk.Separator(self.frame).grid(row=row + 2, column=0,
                                        sticky="ew", pady=2)
        return row + 3, boxes

    @staticmethod
    def _add_choice(parent, column, text, height):
        parent.columnconfigure(column, weight=1, uniform="choices")
        frame = ttk.Frame(parent)
        frame.grid(row=0, column=column, sticky="ew", pady=1)
        frame.columnconfigure(0, weight=1)
        box = tk.Frame(frame, width=INDICATOR_SIZE, height=height,
                       background=GRAY, highlightthickness=1,
                       highlightbackground=GRAY)
        box.grid(row=0, column=0, padx=2)
        box.grid_propagate(False)
        ttk.Label(frame, text=text).grid(row=1, column=0)
        return box

    def _set_indicator(self, name, on, on_color=GREEN):
        self._indicators[name].config(background=on_color if on else RED)
