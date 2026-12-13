"""Life Detection panel tables, pump keys, and protocol fields."""

from basestation.panels.life_carousel import LifeCarouselPanel
from basestation.panels.life_base import (LIFE_TELEMETRY_KEYS,
                                         STATUS_WAITING, life_ready,
                                         life_status_text, pump_is_on,
                                         spec_result_label)
from basestation.panels.life_reservoir import LifeReservoirPanel
from basestation.panels.life_scooper import LifeScooperPanel
from basestation.devices.keyboard import (LIFE_ACTIONS, LIFE_KEY_MAP, HELD,
                                  JUST_PRESSED, JUST_RELEASED, NOT_PRESSED,
                                  Keyboard)
from basestation.protocol import CONSTANTS, MSG, MessageEncoder


def _telemetry(**updates):
    data = {key: 0 for key in LIFE_TELEMETRY_KEYS}
    data.update(updates)
    data.setdefault("_received_at", 1000.0)
    data.setdefault("life_enabled", True)
    return data


class FakeText:
    def __init__(self):
        self.content = ""
        self.tags = {}

    def tag_configure(self, name, **kwargs):
        self.tags[name] = kwargs

    def config(self, **_kwargs):
        pass

    def delete(self, _start, _end):
        self.content = ""

    def insert(self, _index, text, tags=None):
        self.content += text

    def index(self, _index):
        return "1.0"

    def yview(self, *_args):
        return (0.0, 1.0)

    def yview_moveto(self, _fraction):
        pass


def _render(panel_class, telemetry, active=None):
    widget = FakeText()
    panel = object.__new__(panel_class)
    panel.render(widget, telemetry, set(active or ()))
    return widget


def test_number_keys_select_pumps_one_through_ten():
    assert LIFE_KEY_MAP["KEY_1"] == "pump_1_run"
    assert LIFE_KEY_MAP["KEY_9"] == "pump_9_run"
    assert LIFE_KEY_MAP["KEY_0"] == "pump_10_run"
    assert LIFE_KEY_MAP["KEY_F1"] == "spec_profile_next"
    assert LIFE_KEY_MAP["KEY_KP9"] == "pump_9_run"
    assert LIFE_KEY_MAP["KEY_KP0"] == "pump_10_run"
    assert "pump_9_run" in LIFE_ACTIONS
    assert "pump_10_run" in LIFE_ACTIONS


def test_number_key_press_runs_the_matching_pump():
    keyboard = Keyboard()
    keyboard.set_mode("life")
    keyboard._release_debounce = 0.0
    keyboard._handle_key_locked("KEY_0", True)
    assert keyboard.get_life_state()["pump_10_run"] == JUST_PRESSED
    keyboard._handle_key_locked("KEY_0", False)
    assert keyboard.get_life_state()["pump_10_run"] == JUST_RELEASED
    assert keyboard.get_life_state()["pump_10_run"] == NOT_PRESSED

    keyboard._handle_key_locked("KEY_KP9", True)
    assert keyboard.get_life_state()["pump_9_run"] == JUST_PRESSED


def test_pump_bitmask_covers_ten_pumps():
    assert pump_is_on(0b1, 1)
    assert pump_is_on(0b1 << 9, 10)
    assert not pump_is_on(0b1 << 8, 10)
    assert not pump_is_on(None, 1)


def test_spec_result_codes_render_as_chemistry_labels():
    assert spec_result_label({"spec_result": 1}) == (
        "Nile Red: lipid detected")
    assert spec_result_label({"spec_result": 6}) == (
        "Biuret: no protein")
    assert spec_result_label({"spec_result": 0}) == "Unknown"
    assert spec_result_label({"spec_result": 99}) == "99"


def test_life_ready_needs_a_life_packet_not_just_link_time():
    assert not life_ready({"_received_at": 1000.0})
    assert life_ready({"current_cuvette": 1})


def test_life_panels_render_their_own_tables_and_action_keys():
    telemetry = _telemetry(
        current_cuvette=3,
        auger_lift_height_mm=-120,
        wiper_angle_centideg=9000,
        pump_bitmask=(1 << 0) | (1 << 9),
        pump_duty=100,
        humidity_pct=55,
    )
    active = {"pump_10_run", "auger_fwd"}
    scooper = _render(LifeScooperPanel, telemetry, active).content
    reservoir = _render(LifeReservoirPanel, telemetry, active).content
    carousel = _render(LifeCarouselPanel, telemetry, active).content

    assert "SCOOPERS / AUGER" in scooper
    assert "[E] Auger +" in scooper
    assert "| UNITS |" in scooper
    assert "deg" in scooper and "mm" in scooper

    assert "RESERVOIR / PUMPS 1-8 (%)" in reservoir
    assert "TEMPERATURES (F)" in reservoir
    assert "|1-4|100" in reservoir
    assert "[0] Stepper 2" in reservoir

    assert "CAROUSEL / ENVIRONMENT" in carousel
    assert "Cuvette" in carousel
    assert "SPECTROMETER" not in carousel


def test_life_status_text_reports_stop_and_disabled():
    assert life_status_text({}) == STATUS_WAITING
    assert "E-STOP" in life_status_text(
        _telemetry(rover_estop=True))
    assert "disabled" in life_status_text(
        _telemetry(life_enabled=False)).lower()


def test_life_panel_renders_structure_with_dashes_before_telemetry():
    widget = FakeText()
    panel = object.__new__(LifeScooperPanel)
    panel.text = widget
    panel._last_state = None
    panel._show_not_ready()
    assert "SCOOPERS / AUGER" in widget.content
    assert "| Scoop 1  |     - |   deg |" in widget.content
    assert "| Limit 1  |     - |       |" in widget.content
    assert "NOT READY" not in widget.content
    assert "Waiting" not in widget.content


def test_pump_nine_and_ten_are_on_the_wire():
    encoder = MessageEncoder()
    payload = {"pump_9_run": JUST_PRESSED, "pump_10_run": HELD}
    encoded = encoder.encode_data(payload, MSG.LIFE_STATE_ID)
    decoded, message_id = encoder.decode_data(encoded)
    assert message_id == CONSTANTS.COMPACT_MESSAGES.LIFE_STATE_ID
    assert decoded["pump_9_run"] == JUST_PRESSED
    assert decoded["pump_10_run"] == HELD


def test_pump_bitmask_is_wide_enough_for_ten_pumps():
    encoder = MessageEncoder()
    encoded = encoder.encode_data(
        {"pump_bitmask": (1 << 9) | 3}, MSG.LIFE_DETECTION_ID)
    decoded, _ = encoder.decode_data(encoded)
    assert decoded["pump_bitmask"] == (1 << 9) | 3
