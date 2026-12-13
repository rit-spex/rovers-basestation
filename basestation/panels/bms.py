# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : bms.py
# purpose       : BMS panel: pack, cell, and current-sense readouts
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Battery-management panel for the Telemetry page.

Expected telemetry keys (the rover side must publish these):
  battery_voltage, battery_percent
  cell_1_voltage ... cell_6_voltage
  cell_1_percent ... cell_6_percent
  current_36v_1 ... current_36v_4
  current_24v_1 ... current_24v_4
  current_12v_1, current_12v_2
  current_5v_1, current_5v_2
"""

from basestation.panels.base import TextPanel, editing_text
from basestation.panels.telemetry_render import (
    configure_telemetry_tags, format_value)

CELL_COUNT = 6
BMS_VOLTAGE_KEY = "battery_voltage"
BMS_PERCENT_KEY = "battery_percent"
CELL_VOLTAGE_KEYS = tuple(
    f"cell_{number}_voltage" for number in range(1, CELL_COUNT + 1))
CELL_PERCENT_KEYS = tuple(
    f"cell_{number}_percent" for number in range(1, CELL_COUNT + 1))
CURRENT_RAILS = (
    ("36V", tuple(f"current_36v_{number}" for number in range(1, 5))),
    ("24V", tuple(f"current_24v_{number}" for number in range(1, 5))),
    ("12V", tuple(f"current_12v_{number}" for number in range(1, 3))),
    ("5V", tuple(f"current_5v_{number}" for number in range(1, 3))),
)
BMS_TELEMETRY_KEYS = frozenset((
    BMS_VOLTAGE_KEY,
    BMS_PERCENT_KEY,
    *CELL_VOLTAGE_KEYS,
    *CELL_PERCENT_KEYS,
    *(key for _rail, keys in CURRENT_RAILS for key in keys),
))
_STATE_KEYS = tuple(sorted(BMS_TELEMETRY_KEYS))


def bms_ready(telemetry: dict) -> bool:
    """True once the rover has sent at least one BMS field."""
    return any(key in telemetry for key in BMS_TELEMETRY_KEYS)


def render_bms(widget, telemetry):
    """Insert the full BMS readout; missing values show a dash."""
    widget.insert("end", "BATTERY\n", ("telemetry_group",))
    widget.insert("end", "Battery voltage: ", ("telemetry_text",))
    widget.insert("end", format_value(telemetry, BMS_VOLTAGE_KEY, 2) + " V\n",
                  ("telemetry_text",))
    widget.insert("end", "Stack: ", ("telemetry_text",))
    widget.insert("end", format_value(telemetry, BMS_PERCENT_KEY, 1) + "%\n",
                  ("telemetry_text", "telemetry_bold"))

    widget.insert("end", "\nCELLS\n", ("telemetry_group",))
    widget.insert("end", "  | CELL | VOLTAGE |     % |\n",
                  ("telemetry_text",))
    for number, (voltage_key, percent_key) in enumerate(
            zip(CELL_VOLTAGE_KEYS, CELL_PERCENT_KEYS), start=1):
        widget.insert("end", f"  | {number:>4} | ", ("telemetry_text",))
        widget.insert("end", f"{format_value(telemetry, voltage_key, 3):>7}",
                      ("telemetry_text",))
        widget.insert("end", " | ", ("telemetry_text",))
        widget.insert("end", f"{format_value(telemetry, percent_key, 1):>5}",
                      ("telemetry_text", "telemetry_bold"))
        widget.insert("end", " |\n", ("telemetry_text",))

    widget.insert("end", "\nCURRENT SENSE (A)\n", ("telemetry_group",))
    for rail, keys in CURRENT_RAILS:
        widget.insert("end", f"  {rail:<3} |", ("telemetry_text",))
        for key in keys:
            widget.insert("end", f" {format_value(telemetry, key, 2):>5} |",
                          ("telemetry_text",))
        widget.insert("end", "\n", ("telemetry_text",))


class BMSPanel(TextPanel):
    """Battery pack, six cell voltages/percentages, and current rails."""

    key = "bms"
    title = "BMS"
    use_life_font = True

    def __init__(self, parent):
        super().__init__(parent)
        configure_telemetry_tags(self.text)
        self.reset()

    def render(self, widget, telemetry):
        render_bms(widget, telemetry)

    def update(self, telemetry, snap, module_view="nothing"):
        state_key = tuple(telemetry.get(key) for key in _STATE_KEYS)
        if not self.should_redraw(state_key):
            return
        with editing_text(self.text) as widget:
            self.render(widget, telemetry)

    def reset(self):
        """Redraw the empty layout with dash placeholders."""
        self._last_state = None
        with editing_text(self.text) as widget:
            self.render(widget, {})
