"""Life Detection panel tables, pump keys, and protocol fields."""

from types import SimpleNamespace

from basestation.gui import Display
from basestation.gui_life_elements import (LIFE_TELEMETRY_KEYS, LifePanel,
                                           STATUS_WAITING, life_ready,
                                           life_status_text, pump_is_on)
from basestation.keyboard import (LIFE_ACTIONS, LIFE_KEY_MAP, HELD,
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


def test_life_ready_needs_a_life_packet_not_just_link_time():
    assert not life_ready({"_received_at": 1000.0})
    assert life_ready({"current_cuvette": 1})


def test_life_panel_draws_tables_and_action_keys():
    telemetry = _telemetry(
        current_cuvette=3,
        auger_lift_height_mm=-120,
        wiper_angle_centideg=9000,
        pump_bitmask=(1 << 0) | (1 << 9),
        pump_duty=100,
        humidity_pct=55,
        spec_peak_nm=612,
        spec_peak_counts=900,
    )
    widget = FakeText()
    panel = LifePanel(widget)
    panel.draw(telemetry, {"keyboard": {"pump_10_run": HELD,
                                        "auger_fwd": JUST_PRESSED}})

    assert "ACTIONS" in widget.content
    assert "SCOOPERS / AUGER" in widget.content
    assert "RESERVOIR / PUMPS 1-8 (%)" in widget.content
    assert "TEMPERATURES (F)" in widget.content
    assert "CAROUSEL / ENV / SPEC" in widget.content
    assert "|1-4|100" in widget.content
    assert "[0] Stepper 2" in widget.content
    assert "[E] Auger +" in widget.content
    assert "| UNITS |" in widget.content
    assert "deg" in widget.content and "mm" in widget.content
    assert "612" in widget.content and "nm" in widget.content
    assert "LIFE TELEMETRY: LIVE" in widget.content


def test_life_page_columns_split_scoopers_reservoir_and_carousel():
    telemetry = _telemetry(current_cuvette=3, spec_peak_nm=612)
    left_widget = FakeText()
    middle_widget = FakeText()
    right_widget = FakeText()
    LifePanel(left_widget, section="left").draw(telemetry, {})
    LifePanel(middle_widget, section="middle").draw(telemetry, {})
    LifePanel(right_widget, section="right").draw(telemetry, {})

    assert "ACTIONS" in left_widget.content
    assert "SCOOPERS / AUGER" in left_widget.content
    assert "Pump 1" not in left_widget.content

    assert "RESERVOIR / PUMPS 1-8 (%)" in middle_widget.content
    assert "TEMPERATURES (F)" in middle_widget.content
    assert "Stepper 2" in middle_widget.content
    assert "CAROUSEL / ENVIRONMENT" not in middle_widget.content

    assert "CAROUSEL / ENV / SPEC" in right_widget.content
    assert "Stepper 2" not in right_widget.content
    assert "TEMPERATURES" not in right_widget.content
    assert "SCOOPERS / AUGER" not in right_widget.content
    # The two item/value regions remain merged and start below the keys.
    assert left_widget.content.count("| ITEM") == 1
    assert middle_widget.content.count("| ITEM") == 0
    assert right_widget.content.count("| ITEM") == 1
    assert (left_widget.content.index("ACTIONS")
            < left_widget.content.index("| ITEM"))
    assert (right_widget.content.index("ACTIONS")
            < right_widget.content.index("| ITEM"))


def test_main_module_panel_points_to_the_dedicated_page():
    writes = []
    display = SimpleNamespace(
        _pick_module_view=lambda _telemetry: "life",
        module_frame=SimpleNamespace(config=lambda **_kwargs: None),
        module_text=object(),
        _set_text=lambda _widget, content: writes.append(content),
    )
    Display._draw_module_panel(display, {"life_enabled": True})
    assert "Life Detection page" in writes[-1]


def test_life_status_text_reports_stop_and_disabled():
    assert life_status_text({}) == STATUS_WAITING
    assert "E-STOP" in life_status_text(
        _telemetry(rover_estop=True))
    assert "disabled" in life_status_text(
        _telemetry(life_enabled=False)).lower()


def test_life_panel_waits_for_life_telemetry():
    widget = FakeText()
    panel = LifePanel(widget)
    panel.draw({"_received_at": 1000.0}, {})
    assert "LIFE DETECTION NOT READY" in widget.content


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
