# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : telemetry_page.py
# purpose       : Telemetry page: BMS and sensor cards side by side
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Telemetry page composed of the BMS and Sensors panels."""

try:
    from tkinter import ttk
except ImportError:  # headless machine
    ttk = None

from basestation.panels.bms import BMSPanel, bms_ready
from basestation.panels.sensors import SensorsPanel, sensors_ready

STATUS_WAITING = "Waiting for telemetry"
STATUS_LIVE = "Live"


class TelemetryPage:
    """BMS and Sensors cards on one notebook page."""

    def __init__(self, parent):
        self.frame = ttk.Frame(parent, padding=12)
        self.frame.columnconfigure(0, weight=1, uniform="telemetry")
        self.frame.columnconfigure(1, weight=1, uniform="telemetry")
        self.frame.rowconfigure(1, weight=1)

        header = ttk.Frame(self.frame)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="Telemetry").grid(
            row=0, column=0, sticky="w")
        self._status = ttk.Label(header, text=STATUS_WAITING)
        self._status.grid(row=0, column=1, sticky="e")

        self.bms = BMSPanel(self.frame)
        self.bms.frame.grid(row=1, column=0, sticky="nsew",
                            padx=(0, 8), pady=(10, 0))
        self.sensors = SensorsPanel(self.frame)
        self.sensors.frame.grid(row=1, column=1, sticky="nsew",
                                pady=(10, 0))

        self.panels = (self.bms, self.sensors)

    def update(self, telemetry: dict):
        for panel in self.panels:
            panel.update(telemetry, {})
        ready = bms_ready(telemetry) or sensors_ready(telemetry)
        self._status.config(text=STATUS_LIVE if ready else STATUS_WAITING)

    def clear(self):
        for panel in self.panels:
            panel.reset()
        self._status.config(text=STATUS_WAITING)
