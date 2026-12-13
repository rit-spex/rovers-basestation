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

from basestation.gui import Display, TELEMETRY_TIMEOUT, telemetry_stale
from basestation.panels.inputs import devices_content, xbox_table
from basestation.panels.status import (
    BLUE, GRAY, GREEN, RED, STATUS_ESTOPPED, STATUS_NOT_CONNECTED,
    STATUS_READY, YELLOW, StatusPanel, rover_status_style)
from basestation.devices.keyboard import (HELD, JUST_PRESSED, JUST_RELEASED,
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
    lines = xbox_table({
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
    content = devices_content(
        {"devices": {}, "states": {}, "spacemouse": None})
    assert "SpaceMouse:" not in content

    content = devices_content(
        {"devices": {}, "states": {}, "spacemouse": {"x": 1}})
    assert "SpaceMouse:" in content


def test_keyboard_panel_only_shows_keys_in_use_without_actions():
    content = devices_content({
        "devices": {}, "states": {}, "spacemouse": None,
        "keyboard": {
            "pump_1_run": HELD,
            "pump_2_run": JUST_PRESSED,
            "scooper_arm_1_fwd": NOT_PRESSED,
            "auger_lift_home": JUST_RELEASED,
        },
    }, module_view="life")
    assert "Keyboard:" in content
    assert "[1]" in content and "[2]" in content
    # Only the keys, never their actions or signal names.
    for hidden in (
            "scooper_arm_1_fwd", "pump_1_run", "pump_2_run", "[Q]", "[H]"):
        assert hidden not in content


def test_reset_display_clears_sidebar_and_panels():
    """Stale telemetry resets rover panels but leaves local input content."""
    resets = []
    pages_cleared = []
    shown = []
    page_status = []
    status_resets = []
    display = SimpleNamespace(
        status_panel=SimpleNamespace(
            reset=lambda: (status_resets.append(True)
                           or (STATUS_NOT_CONNECTED, RED))),
        devices_text=FakeWidget("Xbox Wireless Controller:"),
        _module_view="arm",
        _view_override="arm",
        simulation=True,
        _view_var=FakeWidget("Arm"),
        _module_panels={
            "arm": SimpleNamespace(reset=lambda: resets.append("arm")),
            "scooper": SimpleNamespace(
                reset=lambda: resets.append("scooper")),
        },
        life_page=SimpleNamespace(
            clear=lambda: pages_cleared.append("life")),
        spectrometer=SimpleNamespace(
            clear=lambda: pages_cleared.append("spectrometer")),
        _show_main_module_panel=lambda: shown.append(True),
        _set_page_status=lambda text, color: page_status.append(
            (text, color)),
    )

    Display._reset_display(display)

    assert status_resets == [True]
    assert page_status == [(STATUS_NOT_CONNECTED, RED)]

    # Rover panels/pages are reset; Inputs panel content is untouched.
    assert resets == ["arm", "scooper"]
    assert pages_cleared == ["life", "spectrometer"]
    assert shown == [True]

    # The simulation dropdown keeps the operator's selection across the gap.
    assert display._view_override == "arm"
    assert display._view_var.cget("text") == "Arm"


def test_status_panel_reset_clears_sidebar():
    panel = object.__new__(StatusPanel)
    panel._indicators = {
        "Rover Status": FakeWidget(), "Reverse": FakeWidget()}
    panel._indicator_labels = {"Rover Status": FakeWidget("Ready")}
    panel.speed_boxes = {25: FakeWidget()}
    panel.mode_boxes = {0: FakeWidget()}
    panel.comm_label = FakeWidget("Connected")
    panel.updates_label = FakeWidget("Updates: 9")

    assert panel.reset() == (STATUS_NOT_CONNECTED, RED)
    assert panel._indicators["Rover Status"].background == RED
    assert panel._indicator_labels["Rover Status"].cget("text") == (
        STATUS_NOT_CONNECTED)
    assert panel.speed_boxes[25].background == GRAY
    assert panel.mode_boxes[0].background == GRAY
    assert panel.comm_label.cget("text") == "-"
    assert panel.updates_label.cget("text") == "Updates: 0"


def test_status_panel_update_draws_readouts():
    panel = object.__new__(StatusPanel)
    panel._indicators = {
        name: FakeWidget()
        for name in ("Rover Status", "Arm Toggle", "Life Toggle", "Reverse")}
    panel._indicator_labels = {"Rover Status": FakeWidget()}
    panel.speed_boxes = {25: FakeWidget(), 50: FakeWidget()}
    panel.mode_boxes = {0: FakeWidget(), 1: FakeWidget()}
    panel.comm_label = FakeWidget()
    panel.updates_label = FakeWidget()
    telemetry = {"rover_estop": False, "control_mode": 1,
                 "arm_enabled": True, "life_enabled": False}
    snap = {"drive_speed": 25, "reverse": True, "auto_state": 0,
            "simulation": True, "updates": 7}

    assert panel.update(telemetry, snap) == (STATUS_READY, GREEN)
    assert panel.speed_boxes[25].background == BLUE
    assert panel.speed_boxes[50].background == GRAY
    assert panel.mode_boxes[1].background == GREEN  # confirmed by rover
    assert panel.mode_boxes[0].background == BLUE   # operator selection
    assert panel._indicators["Arm Toggle"].background == GREEN
    assert panel._indicators["Life Toggle"].background == RED
    assert panel._indicators["Reverse"].background == GREEN
    assert panel.comm_label.cget("text") == "Connected (SIMULATION)"
    assert panel.updates_label.cget("text") == "Updates: 7"


def test_draw_status_mirrors_rover_status_on_tab_pill():
    page_status = []
    display = SimpleNamespace(
        status_panel=SimpleNamespace(
            update=lambda telemetry, snap: rover_status_style(telemetry)),
        _set_page_status=lambda text, color: page_status.append(
            (text, color)),
    )
    base = {"drive_speed": 0, "reverse": False, "auto_state": 0,
            "simulation": False, "updates": 1}
    for telemetry, expected_text, expected_color in (
            ({}, STATUS_NOT_CONNECTED, RED),
            ({"rover_estop": True}, STATUS_ESTOPPED, YELLOW),
            ({"rover_estop": False}, STATUS_READY, GREEN)):
        snap = dict(base, telemetry=telemetry)
        Display._draw_status(display, snap)
        assert page_status[-1] == (expected_text, expected_color)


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


class FakePanel:
    def __init__(self):
        self.visible = False
        self.options = {}

    def grid(self):
        self.visible = True

    def grid_remove(self):
        self.visible = False

    def config(self, **kwargs):
        self.options.update(kwargs)


def test_main_module_panel_follows_mode_and_life_selection():
    frames = {key: FakePanel() for key in ("arm", "auto", "carousel")}
    panels = {key: SimpleNamespace(frame=frame)
              for key, frame in frames.items()}
    placeholder = FakePanel()
    display = SimpleNamespace(
        _module_view="life", _life_panel_key="carousel",
        _module_panels=panels, _module_placeholder=placeholder,
        _visible_module_panel="unset")
    display._main_module_panel_key = (
        lambda: Display._main_module_panel_key(display))
    display._set_placeholder_text = (
        lambda: Display._set_placeholder_text(display))

    assert display._main_module_panel_key() == "carousel"
    Display._show_main_module_panel(display)
    assert frames["carousel"].visible
    assert not frames["arm"].visible
    assert not frames["auto"].visible
    assert not placeholder.visible

    display._module_view = "auto"
    Display._show_main_module_panel(display)
    assert frames["auto"].visible
    assert not frames["arm"].visible
    assert not frames["carousel"].visible

    display._module_view = "arm"
    Display._show_main_module_panel(display)
    assert frames["arm"].visible
    assert not frames["auto"].visible
    assert not frames["carousel"].visible
    assert not placeholder.visible

    display._module_view = "nothing"
    Display._show_main_module_panel(display)
    assert placeholder.visible
    assert placeholder.options["text"] == "Waiting for rover telemetry..."
    assert not frames["arm"].visible


def test_shift_page_keys_cycle_life_panels_in_life_mode():
    cycles = []
    pages = []
    display = SimpleNamespace(
        _module_view="life",
        _cycle_life_panel=lambda delta: cycles.append(delta),
        _switch_page=lambda delta: pages.append(delta),
    )
    event = SimpleNamespace(state=0x0001)  # Shift

    assert Display._on_page_key(display, event, 1) == "break"
    assert cycles == [1]
    assert pages == []

    display._module_view = "arm"
    assert Display._on_page_key(display, event, -1) is None
    assert pages == [-1]

    event.state = 0
    assert Display._on_page_key(display, event, 1) is None
    assert pages == [-1, 1]
