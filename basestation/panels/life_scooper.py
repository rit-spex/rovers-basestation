# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : life_scooper.py
# purpose       : Life Scooper panel
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Life Scooper panel: scoop, lift, auger, and wiper controls."""

from basestation.panels.base import insert_action_chips, insert_item_table
from basestation.panels.life_base import (
    LifePanel, display_value, scaled_value, switch_value)

ACTION_GROUPS = (
    ("Scoopers", (
        ("Q", "Scoop1 +", "scooper_arm_1_fwd"),
        ("A", "Scoop1 -", "scooper_arm_1_rev"),
        ("F", "Scoop2 +", "scooper_arm_2_fwd"),
        ("G", "Scoop2 -", "scooper_arm_2_rev"),
        ("T", "Lift1 Up", "scooper_lift_1_up"),
        ("Y", "Lift1 Dn", "scooper_lift_1_down"),
        ("U", "Lift2 Up", "scooper_lift_2_up"),
        ("I", "Lift2 Dn", "scooper_lift_2_down"),
    )),
    ("Auger / Wiper", (
        ("E", "Auger +", "auger_fwd"),
        ("D", "Auger -", "auger_rev"),
        ("W", "Auger Up", "auger_lift_up"),
        ("S", "Auger Dn", "auger_lift_down"),
        ("H", "Auger Home", "auger_lift_home"),
        ("O", "Wiper CW", "wiper_cw"),
        ("P", "Wiper CCW", "wiper_ccw"),
        ("K", "Wiper Home", "wiper_home"),
    )),
)


class LifeScooperPanel(LifePanel):
    key = "scooper"
    title = "Life Scooper"

    def render(self, widget, telemetry, active):
        insert_action_chips(widget, active, ACTION_GROUPS)
        widget.insert("end", "SCOOPERS / AUGER\n", ("life_group",))
        rows = (
            ("Scoop 1",
             scaled_value(telemetry, "scooper_arm_1_angle_centideg"), "deg"),
            ("Scoop 2",
             scaled_value(telemetry, "scooper_arm_2_angle_centideg"), "deg"),
            ("Auger", display_value(telemetry, "auger_lift_height_mm"), "mm"),
            ("Wiper",
             scaled_value(telemetry, "wiper_angle_centideg"), "deg"),
            ("Limit 1", switch_value(telemetry, "limit_switch_1"), ""),
            ("Limit 2", switch_value(telemetry, "limit_switch_2"), ""),
            ("Limit 3", switch_value(telemetry, "limit_switch_3"), ""),
            ("Auger LS", switch_value(telemetry, "auger_limit_switch"), ""),
        )
        insert_item_table(widget, rows)
