# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : life_base.py
# purpose       : life telemetry values and shared panel lifecycle
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Life Detection telemetry values and shared panel lifecycle.

Each Life panel owns its own layout in ``render()``; this module supplies
the telemetry constants, formatting helpers, readiness/status rules, and
the common Text-panel bookkeeping they all use.
"""

import time

from basestation.devices.keyboard import HELD, JUST_PRESSED
from basestation.panels.base import TextPanel, editing_text
from basestation.panels.life_render import configure_life_tags
from basestation.panels.telemetry_render import PLACEHOLDER, format_value

# Keep in sync with life_detection.life_spectrum.RESULT_LABELS.  The
# basestation is deployed separately from the rover ROS workspace, so the
# labels are kept local instead of importing the rover package here.
SPEC_RESULT_LABELS = {
    0: "Unknown",
    1: "Nile Red: lipid detected",
    2: "Nile Red: no lipid",
    3: "Benedict's: carbohydrate detected",
    4: "Benedict's: no carbohydrate",
    5: "Biuret: protein detected",
    6: "Biuret: no protein",
    7: "Ninhydrin: amino acid detected",
    8: "Ninhydrin: no amino acid",
}

DC_PUMP_COUNT = 8
STEPPER_PUMP_COUNT = 2
PUMP_COUNT = DC_PUMP_COUNT + STEPPER_PUMP_COUNT
PUMP_SIGNALS = tuple(
    f"pump_{number}_run" for number in range(1, PUMP_COUNT + 1))
TEMP_KEYS = tuple(f"temp_{number}_deg_f" for number in range(1, 9))
LIFE_TELEMETRY_KEYS = frozenset((
    "current_cuvette", "auger_lift_height_mm", "wiper_angle_centideg",
    "scooper_arm_1_angle_centideg", "scooper_arm_2_angle_centideg",
    "limit_switch_1", "limit_switch_2", "limit_switch_3",
    "auger_limit_switch", "pump_bitmask", "pump_duty",
    "ultrasonic_cm", "humidity_pct", "heater_on", "heater_temp_deg_f",
    "halogen_on", "spec_result", "spec_peak_nm", "spec_peak_counts",
    "spec_state", "fault_flags", *TEMP_KEYS,
))
STATUS_WAITING = "Waiting for life-detection telemetry"


def life_ready(telemetry: dict) -> bool:
    """True once the rover has sent a life-detection telemetry packet."""
    return any(key in telemetry for key in LIFE_TELEMETRY_KEYS)


def life_status_text(telemetry: dict) -> str:
    """Header status line for the Life Detection panels."""
    if not life_ready(telemetry):
        return STATUS_WAITING
    if telemetry.get("rover_estop"):
        return "E-STOP active - outputs inhibited"
    if not telemetry.get("life_enabled"):
        return "Life Detection disabled - outputs inhibited"
    received = telemetry.get("_received_at")
    if not isinstance(received, (int, float)):
        return "Live"
    age = int(max(0.0, time.time() - received))
    stamp = time.strftime("%H:%M:%S", time.localtime(received))
    return f"Live | last packet {stamp} ({age}s)"


def pump_is_on(bitmask, number: int) -> bool:
    """True when pump ``number`` (1-based) is on in the telemetry bitmask."""
    try:
        bitmask = int(bitmask)
    except (TypeError, ValueError):
        return False
    return bool(bitmask & (1 << (number - 1)))


def int_value(telemetry, key, default=0):
    try:
        return int(telemetry.get(key, default) or 0)
    except (TypeError, ValueError):
        return default


def spec_result_label(telemetry):
    code = int_value(telemetry, "spec_result")
    return SPEC_RESULT_LABELS.get(code, str(code))


def centidegree_value(telemetry, key):
    try:
        return f"{float(telemetry.get(key)) / 100.0:.1f}"
    except (TypeError, ValueError):
        return "--"


def display_value(telemetry, key, decimals=0):
    """Format a life value the BMS way: a dash when it is absent."""
    return format_value(telemetry, key, decimals)


def scaled_value(telemetry, key, divisor=100.0, decimals=1):
    """Format a scaled value, keeping the dash placeholder for no data."""
    value = telemetry.get(key)
    if value is None:
        return PLACEHOLDER
    try:
        return f"{float(value) / divisor:.{decimals}f}"
    except (TypeError, ValueError):
        return str(value)


def on_off_value(telemetry, key):
    """ON/OFF readout that uses a dash until the field has arrived."""
    value = telemetry.get(key)
    if value is None:
        return PLACEHOLDER
    return "ON" if value else "OFF"


def switch_value(telemetry, key):
    """Limit-switch readout that uses a dash until the field has arrived."""
    value = telemetry.get(key)
    if value is None:
        return PLACEHOLDER
    return switch_text(value)


def fault_value(telemetry, key="fault_flags"):
    """Hex fault bitmask, or a dash when the rover has not sent it."""
    value = telemetry.get(key)
    if value is None:
        return PLACEHOLDER
    return f"0x{int_value(telemetry, key):04X}"


def switch_text(on) -> str:
    return "[x]" if on else "[ ]"


class LifePanel(TextPanel):
    use_life_font = True

    def __init__(self, parent):
        super().__init__(parent)
        configure_life_tags(self.text)

    def render(self, widget, telemetry, active):
        raise NotImplementedError

    def update(self, telemetry, snap, module_view="nothing"):
        key_state = snap.get("keyboard") or {}
        active = {signal for signal, state in key_state.items()
                  if state in (JUST_PRESSED, HELD)}
        received = telemetry.get("_received_at")
        age_bucket = (int(max(0.0, time.time() - received))
                      if isinstance(received, (int, float)) else None)
        state_key = (
            self.key,
            tuple(telemetry.get(key) for key in sorted(LIFE_TELEMETRY_KEYS)),
            tuple(sorted(active)),
            age_bucket,
        )
        if not self.should_redraw(state_key):
            return
        with editing_text(self.text) as widget:
            self.render(widget, telemetry, active)

    def reset(self):
        self._last_state = None
        self._show_not_ready()

    def _show_not_ready(self):
        """Draw the panel structure with dash placeholders for missing data."""
        if not self.should_redraw(("not_ready", self.key)):
            return
        with editing_text(self.text) as widget:
            self.render(widget, {}, set())
