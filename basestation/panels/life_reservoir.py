# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : life_reservoir.py
# purpose       : Life Reservoir panel
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Life Reservoir panel: pumps and temperature probes."""

from basestation.panels.base import insert_action_chips, text_table
from basestation.panels.life_base import (
    DC_PUMP_COUNT, PUMP_SIGNALS, TEMP_KEYS, LifePanel, display_value,
    pump_is_on)

ACTION_GROUPS = (
    ("Pumps 1-8 / Steppers 9-10", tuple(
        (str(number % 10),
         f"Stepper {number - DC_PUMP_COUNT}"
         if number > DC_PUMP_COUNT else f"Pump {number}",
         signal)
        for number, signal in enumerate(PUMP_SIGNALS, start=1))),
)


def pump_table(telemetry) -> list[str]:
    """Eight DC pumps in two four-column bands, values are percent."""
    bitmask = telemetry.get("pump_bitmask")
    if bitmask is None:
        values = ["-"] * DC_PUMP_COUNT
    else:
        values = [
            "100" if pump_is_on(bitmask, number) else "0"
            for number in range(1, DC_PUMP_COUNT + 1)
        ]
    return text_table(("PUMP", "P1", "P2", "P3", "P4"), (
        ("1-4", *values[:4]),
        ("5-8", *values[4:]),
    ), indent="", min_width=3, compact_first=True)


def temperature_table(telemetry) -> list[str]:
    """Two four-column bands for the eight temperature probes."""
    values = [display_value(telemetry, key) for key in TEMP_KEYS]
    return text_table(("TEMP", "T1", "T2", "T3", "T4"), (
        ("1-4", *values[:4]),
        ("5-8", *values[4:]),
    ), indent="", min_width=3, compact_first=True)


class LifeReservoirPanel(LifePanel):
    key = "reservoir"
    title = "Life Reservoir"

    def render(self, widget, telemetry, active):
        insert_action_chips(widget, active, ACTION_GROUPS)

        widget.insert("end", "RESERVOIR / PUMPS 1-8 (%)\n",
                      ("life_group",))
        for line in pump_table(telemetry):
            widget.insert("end", line + "\n", ("life_text",))
        widget.insert(
            "end", "  Hold 1-8: DC pump at 100%\n", ("life_off",))
        widget.insert("end", "  Hold 9/0: stepper run\n", ("life_off",))
        widget.insert("end", "  Release: 0%\n", ("life_off",))
        widget.insert("end", "\n", ("life_text",))

        widget.insert("end", "TEMPERATURES (F)\n", ("life_group",))
        for line in temperature_table(telemetry):
            widget.insert("end", line + "\n", ("life_text",))
