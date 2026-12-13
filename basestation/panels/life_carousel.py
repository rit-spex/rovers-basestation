# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : life_carousel.py
# purpose       : Life Carousel panel
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Life Carousel panel: carousel and environment controls."""

from basestation.panels.base import insert_action_chips, insert_item_table
from basestation.panels.life_base import LifePanel, int_value

ACTION_GROUPS = (
    ("Carousel", (
        ("R", "Caro +", "carousel_next"),
        ("J", "Caro -", "carousel_prev"),
        ("L", "Caro Home", "carousel_home"),
    )),
)


class LifeCarouselPanel(LifePanel):
    key = "carousel"
    title = "Life Carousel"

    def render(self, widget, telemetry, active):
        insert_action_chips(widget, active, ACTION_GROUPS)
        widget.insert("end", "CAROUSEL / ENVIRONMENT\n", ("life_group",))
        rows = (
            ("Cuvette", int_value(telemetry, "current_cuvette"), ""),
            ("Humidity", int_value(telemetry, "humidity_pct"), "%"),
            ("Ultrasonic", int_value(telemetry, "ultrasonic_cm"), "cm"),
            ("Pump duty", int_value(telemetry, "pump_duty"), "%"),
            ("Heater", "ON" if telemetry.get("heater_on") else "OFF", ""),
            ("Heat temp", int_value(telemetry, "heater_temp_deg_f"), "F"),
            ("Halogen",
             "ON" if telemetry.get("halogen_on") else "OFF", ""),
            ("Faults", f"0x{int_value(telemetry, 'fault_flags'):04X}", ""),
        )
        insert_item_table(widget, rows)
