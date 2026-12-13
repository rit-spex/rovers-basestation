# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : arm_page.py
# purpose       : Arm page: arm controls and ToF distance grid
# created on    : 12/13/2026
# ------------------------------------------------------------------
"""Arm notebook page: ArmPanel on the left, 4x4 ToF grid on the right."""

try:
    from tkinter import ttk
except ImportError:  # headless machine
    ttk = None

from basestation.panels.arm import ArmPanel, arm_ready
from basestation.panels.tof import TofPanel, tof_ready

STATUS_WAITING = "Waiting for telemetry"
STATUS_LIVE = "Live"


class ArmPage:
    """Arm controls beside a colored 4x4 time-of-flight distance grid."""

    def __init__(self, parent):
        self.frame = ttk.Frame(parent, padding=12)
        self.frame.columnconfigure(0, weight=1, uniform="arm")
        self.frame.columnconfigure(1, weight=1, uniform="arm")
        self.frame.rowconfigure(1, weight=1)

        header = ttk.Frame(self.frame)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="Arm").grid(row=0, column=0, sticky="w")
        self._status = ttk.Label(header, text=STATUS_WAITING)
        self._status.grid(row=0, column=1, sticky="e")

        self.arm = ArmPanel(self.frame)
        self.arm.frame.grid(row=1, column=0, sticky="nsew",
                            padx=(0, 8), pady=(10, 0))
        self.tof = TofPanel(self.frame)
        self.tof.frame.grid(row=1, column=1, sticky="nsew", pady=(10, 0))

        self.panels = (self.arm, self.tof)

    def update(self, telemetry: dict, snap=None):
        snap = snap or {}
        for panel in self.panels:
            panel.update(telemetry, snap)
        ready = arm_ready(telemetry) or tof_ready(telemetry)
        self._status.config(text=STATUS_LIVE if ready else STATUS_WAITING)

    def clear(self):
        for panel in self.panels:
            panel.reset()
        self._status.config(text=STATUS_WAITING)
