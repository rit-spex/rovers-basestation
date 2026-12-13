# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : autonomous.py
# purpose       : Autonomous panel: drive IMU telemetry
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Autonomous panel for the Basestation tab."""

from basestation.panels.base import TextPanel, editing_text, insert_item_table
from basestation.panels.telemetry_render import (
    configure_telemetry_tags, format_value)
from basestation.protocol import CONSTANTS

AUTO_SIGNALS = tuple(
    CONSTANTS.PROTOCOL_DEFINITION["messages"]["drive_imu"]["signals"])


def autonomous_rows(telemetry: dict) -> list[tuple[str, str]]:
    """ITEM/VALUE rows, with a dash for any field not received yet."""
    return [
        (signal.replace("_", " ").title(),
         format_value(telemetry, signal, None))
        for signal in AUTO_SIGNALS
    ]


class AutonomousPanel(TextPanel):
    key = "auto"
    title = "Autonomous"

    def __init__(self, parent):
        super().__init__(parent)
        configure_telemetry_tags(self.text)
        self.reset()

    def update(self, telemetry, snap, module_view="nothing"):
        state_key = tuple(telemetry.get(signal) for signal in AUTO_SIGNALS)
        if not self.should_redraw(state_key):
            return
        with editing_text(self.text) as widget:
            widget.insert("end", "DRIVE IMU\n", ("telemetry_group",))
            insert_item_table(widget, autonomous_rows(telemetry),
                              headers=("ITEM", "VALUE"), tag="telemetry_text")

    def reset(self):
        self._last_state = None
        with editing_text(self.text) as widget:
            widget.insert("end", "DRIVE IMU\n", ("telemetry_group",))
            insert_item_table(widget, autonomous_rows({}),
                              headers=("ITEM", "VALUE"), tag="telemetry_text")
