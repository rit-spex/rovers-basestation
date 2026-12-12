# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : test_gui_display.py
# purpose       : display freshness rules (no Tk widget required)
# created on    : 11/16/2026
# ------------------------------------------------------------------
"""Basestation tab freshness: local input state must not blank out while
the rover has not sent telemetry yet."""

from types import SimpleNamespace

from basestation.gui import (GRAY, GREEN, RED, TELEMETRY_TIMEOUT, YELLOW,
                             STATUS_ESTOPPED, STATUS_NOT_CONNECTED,
                             STATUS_READY, Display, rover_status_style,
                             telemetry_stale)
from basestation.keyboard import (HELD, JUST_PRESSED, JUST_RELEASED,
                                  NOT_PRESSED)

NOW = 1000.0


def test_no_telemetry_ever_is_not_stale():
    # The pad/keyboard/devices and link status must stay visible while the
    # rover is connected but silent; only stale rover data is cleared.
    assert not telemetry_stale({}, NOW)


def test_fresh_telemetry_is_not_stale():
    assert not telemetry_stale({"_received_at": NOW - 0.1}, NOW)


def test_telemetry_that_went_quiet_is_stale():
    old = NOW - TELEMETRY_TIMEOUT - 0.1
    assert telemetry_stale({"_received_at": old}, NOW)


def test_non_numeric_received_at_is_ignored():
    assert not telemetry_stale({"_received_at": None}, NOW)
    assert not telemetry_stale({"_received_at": "not a timestamp"}, NOW)


def test_rover_status_is_red_until_telemetry_arrives():
    assert rover_status_style({}) == (STATUS_NOT_CONNECTED, RED)


def test_rover_status_is_yellow_while_estopped():
    assert rover_status_style({"rover_estop": True}) == (
        STATUS_ESTOPPED, YELLOW)


def test_rover_status_is_green_when_ready():
    assert rover_status_style({"rover_estop": False}) == (
        STATUS_READY, GREEN)


def _cells(line):
    return [cell.strip() for cell in line.split("|")[1:-1]]


def test_xbox_table_shows_scaled_signal_and_raw_sticks():
    lines = Display._xbox_table({
        "AXIS_LY": 100, "AXIS_RY": 150,
        "A": True, "B": False, "X": False, "Y": True,
        "LEFT_BUMPER": False, "RIGHT_BUMPER": True,
        "AXIS_LT": True, "AXIS_RT": False,
    }, raw_sticks={"AXIS_LY": 0.5, "AXIS_RY": -0.25})
    assert len(set(map(len, lines))) == 1  # all rows padded alike
    assert _cells(lines[0]) == ["Axis", "Left", "Right"]
    assert _cells(lines[1]) == ["Signal", "100", "150"]
    assert _cells(lines[2]) == ["Sticks", "+0.50", "-0.25"]
    assert _cells(lines[3]) == ["A/B", "X", "-"]
    assert _cells(lines[4]) == ["X/Y", "-", "X"]
    assert _cells(lines[5]) == ["Bumpers", "-", "X"]
    assert _cells(lines[6]) == ["Triggers", "X", "-"]


class FakeWidget:
    def __init__(self, text=""):
        self.options = {"text": text}
        self.background = None

    def config(self, **kwargs):
        self.options.update({k: v for k, v in kwargs.items() if k == "text"})
        if "background" in kwargs:
            self.background = kwargs["background"]

    def cget(self, key):
        return self.options.get(key)


def test_devices_panel_hides_a_disconnected_spacemouse():
    display = SimpleNamespace(
        _module_view="nothing",
        _xbox_table=Display._xbox_table,
        _spacemouse_table=Display._spacemouse_table,
    )
    content = Display._devices_content(
        display, {"devices": {}, "states": {}, "spacemouse": None})
    assert "SpaceMouse:" not in content

    content = Display._devices_content(
        display, {"devices": {}, "states": {}, "spacemouse": {"x": 1}})
    assert "SpaceMouse:" in content


def test_keyboard_panel_only_shows_keys_in_use_without_actions():
    display = SimpleNamespace(
        _module_view="life",
        _xbox_table=Display._xbox_table,
        _spacemouse_table=Display._spacemouse_table,
    )
    content = Display._devices_content(display, {
        "devices": {}, "states": {}, "spacemouse": None,
        "keyboard": {
            "pump_1_run": HELD,
            "pump_2_run": JUST_PRESSED,
            "scooper_arm_1_fwd": NOT_PRESSED,
            "auger_lift_home": JUST_RELEASED,
        },
    })
    assert "Keyboard:" in content
    assert "[1]" in content and "[2]" in content
    # Only the keys, never their actions or signal names.
    for hidden in (
            "scooper_arm_1_fwd", "pump_1_run", "pump_2_run", "[Q]", "[H]"):
        assert hidden not in content


def test_reset_display_clears_sidebar_and_module_panel():
    """Stale telemetry must clear rover state but keep local input devices."""
    text_writes = []
    resets = []
    display = SimpleNamespace(
        _indicators={"Rover Status": FakeWidget()},
        _indicator_labels={"Rover Status": FakeWidget("Ready")},
        speed_boxes={25: FakeWidget()},
        mode_boxes={0: FakeWidget()},
        comm_label=FakeWidget("Connected"),
        updates_label=FakeWidget("Updates: 9"),
        devices_text=FakeWidget("Xbox Wireless Controller:"),
        module_text=FakeWidget("Arm Module data"),
        module_frame=FakeWidget("Arm Module"),
        _module_view="arm",
        _view_override="arm",
        simulation=True,
        _view_var=FakeWidget("Arm"),
        _set_text=lambda widget, content: text_writes.append((widget, content)),
        arm_panel=SimpleNamespace(reset=lambda: resets.append(True)),
    )

    Display._reset_display(display)

    # Far-left status reset.
    assert display._indicators["Rover Status"].background == RED
    assert display._indicator_labels["Rover Status"].cget("text") == (
        STATUS_NOT_CONNECTED)
    assert display.speed_boxes[25].background == GRAY
    assert display.mode_boxes[0].background == GRAY
    assert display.comm_label.cget("text") == "-"
    assert display.updates_label.cget("text") == "Updates: 0"

    # The rover-derived module panel resets and drops its cached state.
    assert text_writes == [
        (display.module_text, "Waiting for rover telemetry...")]
    assert display.module_frame.cget("text") == "Module Info"
    assert resets == [True]

    # Local input device content is preserved.
    assert display.devices_text.cget("text") == "Xbox Wireless Controller:"

    # The simulation dropdown keeps the operator's selection across the gap.
    assert display._view_override == "arm"
    assert display._view_var.cget("text") == "Arm"


def _module_display(**overrides):
    display = SimpleNamespace(
        simulation=False,
        _view_override=None,
        _module_view="nothing",
        _view_dropdown=None,
        _view_var=FakeWidget("None"),
    )

    def set_view(view):
        display._module_view = view

    display._set_module_view = set_view
    for key, value in overrides.items():
        setattr(display, key, value)
    return display


def test_module_view_follows_the_live_enable_bit():
    display = _module_display()
    assert Display._pick_module_view(
        display, {"rover_estop": False, "life_enabled": True}) == "life"


def test_module_view_stays_on_the_last_module_while_estopped():
    """An E-STOP clears the enable bits but keeps the module data visible."""
    display = _module_display(_module_view="arm")
    assert Display._pick_module_view(display, {"rover_estop": True}) == "arm"


def test_module_view_falls_back_to_none_without_a_module():
    display = _module_display()
    assert Display._pick_module_view(
        display, {"rover_estop": True}) == "nothing"
