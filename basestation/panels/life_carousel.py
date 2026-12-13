# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : life_carousel.py
# purpose       : Life Carousel panel
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Life Carousel panel: carousel and environment controls."""

from basestation.panels.base import insert_action_chips, insert_item_table
from basestation.panels.life_base import (
    LifePanel, display_value, fault_value, on_off_value)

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
            ("Cuvette", display_value(telemetry, "current_cuvette"), ""),
            ("Humidity", display_value(telemetry, "humidity_pct"), "%"),
            ("Ultrasonic", display_value(telemetry, "ultrasonic_cm"), "cm"),
            ("Pump duty", display_value(telemetry, "pump_duty"), "%"),
            ("Heater", on_off_value(telemetry, "heater_on"), ""),
            ("Heat temp", display_value(telemetry, "heater_temp_deg_f"), "F"),
            ("Halogen", on_off_value(telemetry, "halogen_on"), ""),
            ("Faults", fault_value(telemetry), ""),
        )
        insert_item_table(widget, rows)
