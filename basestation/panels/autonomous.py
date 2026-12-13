# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : autonomous.py
# purpose       : Autonomous panel: drive IMU telemetry
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Autonomous panel for the Basestation tab."""

from basestation.panels.base import TextPanel, set_text
from basestation.protocol import CONSTANTS

AUTO_SIGNALS = tuple(
    CONSTANTS.PROTOCOL_DEFINITION["messages"]["drive_imu"]["signals"])


class AutonomousPanel(TextPanel):
    key = "auto"
    title = "Autonomous"

    def update(self, telemetry, snap, module_view="nothing"):
        rows = [f"{key}: {telemetry[key]}"
                for key in AUTO_SIGNALS if key in telemetry]
        set_text(
            self.text,
            "\n".join(rows) if rows
            else "Waiting for autonomous telemetry...")

    def reset(self):
        set_text(self.text, "Waiting for rover telemetry...")
