# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : test_basestation.py
# purpose       : wire-format and behavior checks for the basestation
# created on    : 7/12/2026 - Ryan
# last modified : 10/1/2026 - Zach
# ------------------------------------------------------------------
"""The tests that matter: bytes on the wire, input math, and quit paths.

Golden byte strings were derived from protocol.yaml by hand; if these
fail after a protocol change, update the goldens on purpose.
"""

import pytest

import threading
import time
from types import SimpleNamespace

from basestation.app import (AXIS_LY, AXIS_RY, HEARTBEAT_PERIOD,
                             RELEASE_BURST_FRAMES, BaseStation, StreamGate,
                             arm_wire_state, default_lockout_state,
                             xbox_wire_values)
from basestation.comms import Link
from basestation.devices.gamepads import N64, XBOX, Gamepads, detect_type
from basestation.devices.keyboard import (ARM_STATE_SIGNALS, HELD, JUST_PRESSED,
                                  JUST_RELEASED, NOT_PRESSED, Keyboard)
from basestation.protocol import CONSTANTS, MSG, MessageEncoder

ENCODER = MessageEncoder()


def make_gamepads(**kwargs):
    return Gamepads(scan=False, **kwargs)


# ----------------------------------------------------------------------
# Wire format
# ----------------------------------------------------------------------

def test_neutral_states_encode_to_known_bytes():
    states, _ = make_gamepads().snapshot()
    assert ENCODER.encode_data(states[XBOX], MSG.XBOX_ID).hex() == "0264645555"
    assert ENCODER.encode_data(states[N64], MSG.N64_ID).hex() == "0355555540"
    assert ENCODER.encode_data({"timestamp": 0}, MSG.HEARTBEAT_ID).hex() == "010000"
    assert ENCODER.encode_data({}, MSG.QUIT_ID).hex() == "0480"
    assert ENCODER.encode_data({"auto_state": 3}, MSG.AUTO_STATE_ID).hex() == "0503"


def test_button_and_trigger_reach_the_wire():
    pads = make_gamepads()
    pads.handle_event(XBOX, "BTN_SOUTH", 1)   # A pressed
    pads.handle_event(XBOX, "ABS_Z", 200)     # left trigger pulled
    states, _ = pads.snapshot()
    payload = ENCODER.encode_data(states[XBOX], MSG.XBOX_ID)
    # A -> 2 in the first 2-bit slot, AXIS_LT -> 2 in the seventh slot
    assert payload.hex() == "0264649559"


def test_arm_pose_encodes_to_known_bytes():
    pose = {"pose_x": 1234, "pose_y": -500, "pose_z": 650,
            "pose_roll": 100, "pose_pitch": -200, "pose_yaw": 9000}
    payload = ENCODER.encode_data(pose, MSG.ARM_POSE_ID)
    assert payload.hex(" ") == "f7 04 d2 fe 0c 02 8a 00 64 ff 38 23 28"

    decoded, message_id = ENCODER.decode_data(payload)
    assert message_id == MSG.ARM_POSE_ID
    assert decoded == pose


def test_spacemouse_and_keyboard_encode():
    sm = {"x": -100, "y": 50, "z": 0, "rx": 1, "ry": -1, "rz": 32767, "buttons": 3}
    assert ENCODER.encode_data(sm, MSG.SPACEMOUSE_ID).hex(" ") == \
        "06 ff 9c 00 32 00 00 00 01 ff ff 7f ff 00 03"
    kb = Keyboard.life_zero_state() | {
        "scooper_arm_1_fwd": 1, "pump_1_run": 2}
    assert ENCODER.encode_data(kb, MSG.LIFE_STATE_ID).hex(" ") == \
        "07 01 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 02 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00"

    # Arm actions are per-action press states, not a key bitmask.
    arm = Keyboard().get_arm_state()
    arm["flip"] = 1
    assert ENCODER.encode_data(arm, MSG.ARM_STATE_ID).hex(" ") == (
        "08 01 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 "
        "00 00 00 00 00 00 00")


def test_spacemouse_detection_ignores_other_logitech_and_gamepad_devices():
    from basestation.devices.spacemouse import SpaceMouse

    sm = SpaceMouse.__new__(SpaceMouse)
    sm._product_id = CONSTANTS.SPACEMOUSE.PRODUCT_ID
    assert sm._looks_like_spacemouse({
        "vendor_id": 0x046D, "product_id": 0xC625,
        "product_string": "SpacePilot", "usage_page": 0x01, "usage": 0x08})
    assert sm._looks_like_spacemouse({
        "vendor_id": 0x256F, "product_id": 0xC63A,
        "product_string": "SpaceMouse Wireless",
        "usage_page": 0x01, "usage": 0x08})
    assert not sm._looks_like_spacemouse({
        "vendor_id": 0x046D, "product_id": 0xC52B,
        "product_string": "USB Receiver", "usage_page": 0x01, "usage": 0x02})
    assert not sm._looks_like_spacemouse({
        "vendor_id": 0x045E, "product_id": 0x0B13,
        "product_string": "Xbox Wireless Controller",
        "usage_page": 0x01, "usage": 0x05})


def test_lock_all_is_removed_before_encoding():
    state = Keyboard().get_arm_state(include_local=True)
    state["lock_all_joints"] = JUST_PRESSED
    wire = arm_wire_state(state, 0b11111)
    assert "lock_all_joints" not in wire
    assert set(wire) == set(ARM_STATE_SIGNALS.values())


def test_lock_all_expands_to_the_unlocked_joint_toggles():
    state = dict.fromkeys(ARM_STATE_SIGNALS.values(), NOT_PRESSED)
    state["lock_all_joints"] = JUST_PRESSED

    # Joints 0 and 2 are already locked, so L must not toggle those.
    wire = arm_wire_state(state, 0b00101)
    assert "lock_all_joints" not in wire
    for index, pressed in enumerate((False, True, False, True, True)):
        signal = ARM_STATE_SIGNALS[f"toggle_joint_lock:{index}"]
        assert wire[signal] == (JUST_PRESSED if pressed else NOT_PRESSED)


def test_lock_all_with_all_joints_locked_sends_no_pulses():
    state = dict.fromkeys(ARM_STATE_SIGNALS.values(), NOT_PRESSED)
    state["lock_all_joints"] = JUST_PRESSED

    wire = arm_wire_state(state, 0b11111)
    assert set(wire.values()) == {NOT_PRESSED}


def test_lock_all_without_telemetry_is_ignored():
    state = dict.fromkeys(ARM_STATE_SIGNALS.values(), NOT_PRESSED)
    state["lock_all_joints"] = JUST_PRESSED

    wire = arm_wire_state(state, None)
    assert set(wire.values()) == {NOT_PRESSED}


def test_default_lockout_presses_only_the_unlocked_wrists():
    state = dict.fromkeys(ARM_STATE_SIGNALS.values(), NOT_PRESSED)

    wire, complete = default_lockout_state(state, 0b01000)
    assert complete is True
    assert wire[ARM_STATE_SIGNALS["toggle_joint_lock:3"]] == NOT_PRESSED
    assert wire[ARM_STATE_SIGNALS["toggle_joint_lock:4"]] == JUST_PRESSED


def test_default_lockout_skips_wrists_that_are_already_locked():
    state = dict.fromkeys(ARM_STATE_SIGNALS.values(), NOT_PRESSED)

    wire, complete = default_lockout_state(state, 0b11000)
    assert complete is True
    assert set(wire.values()) == {NOT_PRESSED}


def test_default_lockout_waits_for_telemetry():
    state = dict.fromkeys(ARM_STATE_SIGNALS.values(), NOT_PRESSED)

    wire, complete = default_lockout_state(state, None)
    assert complete is False
    assert set(wire.values()) == {NOT_PRESSED}


# ----------------------------------------------------------------------
# Stick math
# ----------------------------------------------------------------------

def test_stick_deadband_speed_and_clamp():
    pads = make_gamepads()
    pads.drive_speed = 100

    pads.handle_event(XBOX, "ABS_Y", 32767)   # full deflection
    assert pads.states[XBOX]["AXIS_LY"] == 200

    pads.handle_event(XBOX, "ABS_Y", -32768)
    assert pads.states[XBOX]["AXIS_LY"] == 0

    pads.handle_event(XBOX, "ABS_Y", 2000)    # inside 10% deadband
    assert pads.states[XBOX]["AXIS_LY"] == 100

    pads.drive_speed = 25                     # scales to 25%
    pads.handle_event(XBOX, "ABS_Y", 32767)
    assert pads.states[XBOX]["AXIS_LY"] == 125

    pads.drive_speed = 100
    pads.reverse_mode = True                  # reverse negates
    pads.handle_event(XBOX, "ABS_Y", 32767)
    assert pads.states[XBOX]["AXIS_LY"] == 0

    # Half deflection follows the 2.3 response curve: 0.5**2.3 ~ 0.203.
    pads.reverse_mode = False
    pads.drive_speed = 100
    pads.handle_event(XBOX, "ABS_Y", 16384)
    assert pads.states[XBOX]["AXIS_LY"] == 120

    # floor boundary raws after the response curve
    pads.handle_event(XBOX, "ABS_Y", -32440)
    assert pads.states[XBOX]["AXIS_LY"] == 2
    pads.drive_speed = 25
    pads.handle_event(XBOX, "ABS_Y", -31129)
    assert pads.states[XBOX]["AXIS_LY"] == 77


def test_reverse_mode_swaps_sticks_on_the_wire():
    state = {"AXIS_LY": 150, "AXIS_RY": 50}
    swapped = xbox_wire_values(state, reverse=True)
    assert swapped["AXIS_LY"] == 50 and swapped["AXIS_RY"] == 150
    assert xbox_wire_values(state, reverse=False) is state


# ----------------------------------------------------------------------
# Modes, auto state, quit
# ----------------------------------------------------------------------

def test_mode_combos():
    pads = make_gamepads()
    assert pads.drive_speed == 0
    pads.handle_event(XBOX, "BTN_SELECT", 1)
    pads.handle_event(XBOX, "ABS_HAT0Y", -1)  # up
    assert pads.reverse_mode is True
    pads.handle_event(XBOX, "ABS_HAT0Y", 1)   # down
    assert pads.reverse_mode is False
    pads.handle_event(XBOX, "BTN_SELECT", 0)

    pads.handle_event(XBOX, "BTN_START", 1)
    pads.handle_event(XBOX, "ABS_HAT0Y", 1)
    assert pads.drive_speed == 0
    pads.handle_event(XBOX, "ABS_HAT0Y", -1)
    assert pads.drive_speed == 0

    pads.handle_event(XBOX, "ABS_HAT0X", -1)
    pads.handle_event(XBOX, "ABS_HAT0X", 0)
    pads.handle_event(XBOX, "ABS_HAT0X", -1)
    assert pads.drive_speed == 0

    speeds = []
    for _ in range(6):
        pads.handle_event(XBOX, "ABS_HAT0X", 0)
        pads.handle_event(XBOX, "ABS_HAT0X", 1)
        speeds.append(pads.drive_speed)
    assert speeds == [25, 50, 75, 100, 100, 100]


def test_drive_speed_recalc_held_stick():
    pads = make_gamepads()
    pads.handle_event(XBOX, "ABS_Y", 32767)
    assert pads.states[XBOX]["AXIS_LY"] == 100

    pads.handle_event(XBOX, "BTN_START", 1)
    pads.handle_event(XBOX, "ABS_HAT0X", 1)
    assert pads.drive_speed == 25
    assert pads.states[XBOX]["AXIS_LY"] == 125


# ----------------------------------------------------------------------
# Trigger E-STOP re-arm
# ----------------------------------------------------------------------

def _click_both_triggers(pads):
    pads.handle_event(XBOX, "ABS_Z", 255)
    pads.handle_event(XBOX, "ABS_RZ", 255)
    pads.handle_event(XBOX, "ABS_Z", 0)
    pads.handle_event(XBOX, "ABS_RZ", 0)


def test_both_triggers_triple_click_requests_estop_reset():
    pads = make_gamepads()
    for _ in range(3):
        _click_both_triggers(pads)
    assert pads.take_estop_reset() is True
    assert pads.take_estop_reset() is False


def test_trigger_clicks_outside_window_do_not_reset():
    pads = make_gamepads()
    pads._both_trigger_clicks = [time.monotonic() - 5.0]
    for _ in range(2):
        _click_both_triggers(pads)
    assert pads.take_estop_reset() is False


def test_triple_trigger_sends_operator_enter():
    pads = make_gamepads()
    link, sent = capture_link()
    station = make_station(pads, link)
    for _ in range(3):
        _click_both_triggers(pads)
    station.cycle()
    frames = frames_for(sent, MSG.OPERATOR_ID)
    assert frames
    assert ENCODER.decode_data(frames[-1])[0] == {"enter": JUST_PRESSED}
    link.close()


def test_display_sticks_track_input_at_zero_drive_speed():
    pads = make_gamepads()
    link, sent = capture_link()
    station = make_station(pads, link)

    pads.handle_event(XBOX, "ABS_Y", 32767)
    snap = station.cycle()

    assert snap["states"][XBOX][AXIS_LY] == 100
    assert snap["raw_sticks"][AXIS_LY] == pytest.approx(1.0)
    # The rover still receives neutral, so 0% drive speed wins on the wire.
    wire = ENCODER.decode_data(frames_for(sent, MSG.XBOX_ID)[-1])[0]
    assert wire[AXIS_LY] == 0.0
    link.close()


def test_auto_state_bumpers_clamp():
    pads = make_gamepads()
    pads.handle_event(XBOX, "BTN_START", 1)
    for _ in range(10):
        pads.handle_event(XBOX, "BTN_TR", 1)
        pads.handle_event(XBOX, "BTN_TR", 0)
    assert pads.auto_state == CONSTANTS.AUTO_STATE.MAX
    for _ in range(10):
        pads.handle_event(XBOX, "BTN_TL", 1)
        pads.handle_event(XBOX, "BTN_TL", 0)
    assert pads.auto_state == 0


def test_quit_buttons():
    quits = []
    pads = make_gamepads(on_quit=lambda: quits.append(1))
    pads.handle_event(XBOX, "BTN_MODE", 1)   # Xbox home
    pads.handle_event(N64, "BTN_START", 1)   # N64 start
    assert len(quits) == 2


def test_gamepad_disconnect_notifies_without_quitting():
    quits, disconnects = [], []
    pads = make_gamepads(
        on_quit=lambda: quits.append(1),
        on_disconnect=lambda: disconnects.append(1))
    pads.devices["pad"] = {"name": "Xbox Wireless Controller", "type": XBOX}

    pads._remove_device("pad")

    assert disconnects == [1]
    assert quits == []


def test_n64_dpad_maps_to_buttons():
    pads = make_gamepads()
    pads.handle_event(N64, "ABS_HAT0Y", -1)
    assert pads.states[N64]["DP_UP"] is True
    assert pads.states[N64]["DP_DOWN"] is False
    pads.handle_event(N64, "ABS_HAT0X", 1)
    assert pads.states[N64]["DP_RIGHT"] is True


def test_detect_type():
    assert detect_type("Xbox Wireless Controller") == XBOX
    assert detect_type("Retrolink N64 DInput") == N64
    assert detect_type("3Dconnexion SpaceMouse Wireless") == "spacemouse"
    assert detect_type("Mystery Pad") is None


# ----------------------------------------------------------------------
# Keyboard state machine
# ----------------------------------------------------------------------

def test_keyboard_press_hold_release_cycle():
    kb = Keyboard()
    kb._release_debounce = 0.0  # no debounce wait in tests
    kb._press_life("pump_1_run")
    assert kb.get_life_state()["pump_1_run"] == JUST_PRESSED
    assert kb.get_life_state()["pump_1_run"] == HELD
    kb._release_life("pump_1_run")
    assert kb.get_life_state()["pump_1_run"] == JUST_RELEASED
    assert kb.get_life_state()["pump_1_run"] == NOT_PRESSED


def test_keyboard_release_debounce_cancels_bounce():
    kb = Keyboard()
    kb._press_life("pump_1_run")
    kb.get_life_state()
    kb._release_life("pump_1_run")
    kb._press_life("pump_1_run")  # bounce within the debounce window
    assert kb.get_life_state()["pump_1_run"] == HELD  # release was cancelled


def test_operator_enter_requires_triple_click():
    kb = Keyboard()
    kb._release_debounce = 0.0  # commit releases immediately in tests
    kb.set_mode("nothing")      # Enter must work without a module selected

    for _ in range(2):
        kb.press_operator("enter")
        kb.release_operator("enter")
        assert kb.get_operator_state()["enter"] == NOT_PRESSED

    kb.press_operator("enter")  # third completed click arms the re-arm pulse
    kb.release_operator("enter")
    assert kb.get_operator_state()["enter"] == JUST_PRESSED
    assert kb.get_operator_state()["enter"] == JUST_RELEASED
    assert kb.get_operator_state()["enter"] == NOT_PRESSED


def test_holding_enter_does_not_count_as_repeated_clicks():
    kb = Keyboard()
    kb.press_operator("enter")
    for _ in range(10):
        # Tk/keyboard auto-repeat: release + press while still held.
        kb.release_operator("enter")
        kb.press_operator("enter")
    kb.release_operator("enter")

    # Let the final release pass the debounce so it counts as one click.
    kb._operator_release_at["enter"] -= kb._release_debounce + 0.01
    assert kb.get_operator_state()["enter"] == NOT_PRESSED


def test_operator_enter_clicks_expire_after_window():
    kb = Keyboard()
    kb._release_debounce = 0.0
    kb._operator_clicks["enter"] = [time.monotonic() - 3.0,
                                    time.monotonic() - 2.5]
    for _ in range(2):
        kb.press_operator("enter")
        kb.release_operator("enter")
        assert kb.get_operator_state()["enter"] == NOT_PRESSED

    # The buffered clicks are stale, so this completes a fresh triple-click.
    kb.press_operator("enter")
    kb.release_operator("enter")
    assert kb.get_operator_state()["enter"] == JUST_PRESSED


def test_keyboard_scan_failure_is_unknown_not_disconnect(monkeypatch):
    import basestation.devices.keyboard as kbmod

    class Boom:
        def DeviceManager(self):
            raise RuntimeError("transient enumeration failure")

    monkeypatch.setattr(kbmod, "inputs", Boom())
    assert Keyboard._scan_keyboards() is None  # not False: must not fake unplug


# ----------------------------------------------------------------------
# Link duplicate suppression
# ----------------------------------------------------------------------

def test_headless_refuses_silent_simulation_fallback(monkeypatch):
    import pytest

    monkeypatch.setenv("XBEE_NO_GUI", "1")
    monkeypatch.delenv("BASESTATION_SIMULATION", raising=False)
    monkeypatch.setattr(Link, "_open_xbee", lambda self: False)
    with pytest.raises(SystemExit):
        Link()  # dead radio on the field Pi must be loud, not simulated

    monkeypatch.setenv("BASESTATION_SIMULATION", "1")
    link = Link()  # explicitly requested simulation is still allowed obv
    assert link.simulation
    link.close()


def test_early_rx_during_connect_does_not_crash(monkeypatch):
    # xbee telemetry can arrive the moment _open_xbee sees the data
    # callback before __init__ finishes, this must not blow up rx
    packet = ENCODER.encode_data({"rover_estop": True}, MSG.ROVER_ESTOP_ID)
    received = []

    def fake_open_xbee(self):
        self._handle_telemetry(packet)  # callback fires mid-connect
        return True

    monkeypatch.setattr(Link, "_open_xbee", fake_open_xbee)
    link = Link(on_telemetry=received.append)
    assert received and received[0]["rover_estop"] is True
    link.close()


def test_truncated_telemetry_is_dropped_not_misdecoded():
    link = Link(connect=False)
    received = []
    link._on_telemetry = received.append

    full = ENCODER.encode_data({}, MSG.ARM_ENCODERS_ID)
    link._handle_telemetry(full)
    assert len(received) == 1

    # stale protocol rover sends 11 byte arm_encoders packets. The codec
    # zero pads short reads, so without a length guard this would silently
    # decode into wrong joint angles instead of being rejected like it should
    link._handle_telemetry(full[:11])
    assert len(received) == 1  # dropped, not delivered as garbage


def test_arm_status_updates_mode_locks_and_flags():
    link = Link(connect=False)
    received = []
    link._on_telemetry = received.append

    status = {
        "arm_error_code": 0,
        "arm_error_arg": 0,
        "arm_error_seq": 7,
        "arm_operation_mode": 4,       # zenith
        "locked_joints": 0b11000,
        "homing_joints": 0b00001,
        "arm_flags": 1 << 7,           # zenith flag
    }
    payload = ENCODER.encode_data(status, MSG.ARM_STATUS_ID)
    assert len(payload) == 11
    link._handle_telemetry(payload)
    link.close()

    assert len(received) == 1
    assert received[0] == status | {
        "_message_name": "arm_status",
        "arm_error_message": "",
    }


def test_arm_status_fields_are_merged_into_telemetry():
    station = object.__new__(BaseStation)
    station.telemetry = {}
    station._telemetry_lock = threading.Lock()
    station.gamepads = make_gamepads()

    station._store_telemetry({
        "arm_operation_mode": 4,
        "locked_joints": 0b11000,
        "homing_joints": 0,
        "arm_flags": 1 << 7,
    })
    station._store_telemetry({"rover_estop": False})

    snap = station.telemetry_snapshot()
    assert snap["arm_operation_mode"] == 4
    assert snap["locked_joints"] == 0b11000
    assert snap["arm_flags"] == 1 << 7
    assert snap["rover_estop"] is False


def test_received_estop_forces_drive_speed_to_zero():
    station = object.__new__(BaseStation)
    station.telemetry = {}
    station._telemetry_lock = threading.Lock()
    station.gamepads = make_gamepads()
    station.gamepads.set_drive_speed(75)
    assert station.gamepads.drive_speed == 75

    station._store_telemetry({"rover_estop": True})
    assert station.gamepads.drive_speed == 0

    station.gamepads.set_drive_speed(50)
    station._store_telemetry({"rover_estop": False})
    assert station.gamepads.drive_speed == 50


def test_link_suppresses_duplicate_payloads():
    link = Link(connect=False)
    sent = []
    link._transmit = lambda payload: sent.append(payload) or True

    link.send(MSG.AUTO_STATE_ID, {"auto_state": 1})
    link.send(MSG.AUTO_STATE_ID, {"auto_state": 1})  # duplicate, suppressed
    link.send(MSG.AUTO_STATE_ID, {"auto_state": 2})
    assert len(sent) == 2

    link.send(MSG.HEARTBEAT_ID, {"timestamp": 5}, force=True)
    link.send(MSG.HEARTBEAT_ID, {"timestamp": 5}, force=True)
    assert len(sent) == 4  # force bypasses suppression


def test_link_pause_drops_sends_and_still_receives():
    """Holding Esc mutes TX without queueing; telemetry keeps flowing."""
    link = Link(connect=False)
    sent = []
    link._transmit = lambda payload, sync=False: sent.append(payload) or True
    received = []
    link._on_telemetry = received.append

    link.pause_transmitting()
    assert not link.transmitting
    link.send(MSG.AUTO_STATE_ID, {"auto_state": 1})
    link.send(MSG.HEARTBEAT_ID, {"timestamp": 1}, force=True)
    link.send_quit()
    assert sent == []

    packet = ENCODER.encode_data({"rover_estop": True}, MSG.ROVER_ESTOP_ID)
    link._handle_telemetry(packet)
    assert received and received[0]["rover_estop"] is True

    # Nothing was cached while muted, so the next send goes out normally.
    link.resume_transmitting()
    assert link.transmitting
    link.send(MSG.AUTO_STATE_ID, {"auto_state": 1})
    assert len(sent) == 1
    link.close()


def test_comms_hold_pauses_and_resumes_the_link():
    link, sent = capture_link()
    station = make_station(make_gamepads(), link)

    BaseStation._set_comms_hold(station, True)
    assert not link.transmitting
    link.send(MSG.AUTO_STATE_ID, {"auto_state": 1})
    assert sent == []

    BaseStation._set_comms_hold(station, False)
    assert link.transmitting
    link.send(MSG.AUTO_STATE_ID, {"auto_state": 1})
    assert len(sent) == 1
    link.close()


def test_device_disconnect_mutes_then_resumes_without_quitting(monkeypatch):
    import basestation.app as appmod

    monkeypatch.setattr(appmod, "DISCONNECT_MUTE_SECONDS", 0.05)
    link, sent = capture_link()
    station = make_station(make_gamepads(), link)

    BaseStation._handle_device_disconnect(station)
    assert not station.quitting
    assert not link.transmitting
    link.send(MSG.AUTO_STATE_ID, {"auto_state": 1})
    assert sent == []

    time.sleep(0.15)
    assert link.transmitting
    link.send(MSG.AUTO_STATE_ID, {"auto_state": 1})
    assert len(sent) == 1
    link.close()


def test_escape_hold_outlasts_a_disconnect_mute(monkeypatch):
    import basestation.app as appmod

    monkeypatch.setattr(appmod, "DISCONNECT_MUTE_SECONDS", 0.05)
    link, sent = capture_link()
    station = make_station(make_gamepads(), link)

    BaseStation._set_comms_hold(station, True)   # Esc held
    BaseStation._handle_device_disconnect(station)
    time.sleep(0.15)
    assert not link.transmitting                  # disconnect window expired,
    link.send(MSG.AUTO_STATE_ID, {"auto_state": 1})  # but Esc still holds
    assert sent == []

    BaseStation._set_comms_hold(station, False)
    assert link.transmitting
    link.send(MSG.AUTO_STATE_ID, {"auto_state": 1})
    assert len(sent) == 1
    link.close()


def test_shutdown_cancels_disconnect_mute_but_not_escape(monkeypatch):
    import basestation.app as appmod

    monkeypatch.setattr(appmod, "DISCONNECT_MUTE_SECONDS", 60.0)
    link, sent = capture_link()
    station = make_station(make_gamepads(), link)

    BaseStation._handle_device_disconnect(station)
    BaseStation._cancel_disconnect_hold(station)
    assert link.transmitting

    BaseStation._set_comms_hold(station, True)   # Esc stays a total mute
    BaseStation._cancel_disconnect_hold(station)
    assert not link.transmitting
    link.close()


def test_cycle_sends_nothing_while_comms_hold_is_active():
    pads = make_gamepads()
    link, sent = capture_link()
    station = make_station(pads, link)

    BaseStation._set_comms_hold(station, True)
    for _ in range(RELEASE_BURST_FRAMES + 2):
        station.cycle()
    assert sent == []

    BaseStation._set_comms_hold(station, False)
    station.cycle()
    assert sent  # normal flow resumes with the current input state
    link.close()


def test_keyboard_comms_mute_tracks_overlapping_escape_sources():
    keyboard = Keyboard()
    events = []
    keyboard.on_comms_mute = events.append

    keyboard.press_comms_mute("keyboard")
    keyboard.press_comms_mute("keyboard")   # OS key repeat
    assert events == [True]

    keyboard.press_comms_mute("sim")
    keyboard.release_comms_mute("keyboard")
    assert events == [True]                 # sim still holds it off
    keyboard.release_comms_mute("sim")
    assert events == [True, False]


def test_tk_escape_is_hold_to_mute():
    keyboard = Keyboard()
    events = []
    keyboard.on_comms_mute = events.append
    event = SimpleNamespace(keysym="Escape", state=0, widget=None)

    assert keyboard._on_tk_event(pressed=True)(event) == "break"
    assert events == [True]
    assert keyboard._on_tk_event(pressed=False)(event) == "break"
    assert events == [True, False]

    # Losing focus while Esc is held must not leave transmission muted.
    keyboard._on_tk_event(pressed=True)(event)
    assert events == [True, False, True]
    keyboard._on_tk_focus_out(event)
    assert events == [True, False, True, False]


def test_heartbeat_runs_independently_of_control_loop():
    """The heartbeat must keep flowing even if cycle() never runs."""
    class FakeLink:
        def __init__(self):
            self.sent = []

        def send(self, message_id, values, force=False):
            self.sent.append((message_id, values, force))
            return True

    station = SimpleNamespace(
        link=FakeLink(),
        _quit=threading.Event(),
        _heartbeat_stop=threading.Event(),
    )
    thread = threading.Thread(
        target=BaseStation._heartbeat_loop, args=(station,), daemon=True)
    thread.start()
    time.sleep(HEARTBEAT_PERIOD * 2.5)
    station._heartbeat_stop.set()
    thread.join(timeout=1.0)
    heartbeats = [sent for sent in station.link.sent
                  if sent[0] == MSG.HEARTBEAT_ID]
    assert len(heartbeats) >= 2
    assert all(sent[2] for sent in heartbeats)  # force=True


class _IdleSpaceMouse:
    def get_state(self):
        return dict.fromkeys(CONSTANTS.SPACEMOUSE.ALL_AXES, 0)

    def is_connected(self):
        return True


def make_station(pads, link, keyboard=None):
    station = object.__new__(BaseStation)
    station.gamepads = pads
    station.spacemouse = _IdleSpaceMouse()
    station.keyboard = keyboard or Keyboard()
    station.link = link
    station.telemetry_snapshot = lambda: {}
    station._gates = {name: StreamGate() for name in (
        "xbox", "spacemouse", "life_state", "arm_state", "operator",
        "auto_state")}
    station._last_auto_state = None
    station._default_lockout_sent = False
    station._quit = threading.Event()
    station._comms_holds = set()
    station._comms_hold_lock = threading.Lock()
    station._disconnect_timer = None
    station._disconnect_seq = 0
    return station


def capture_link():
    link = Link(connect=False)
    sent = []
    link._transmit = lambda payload: sent.append(payload) or True
    return link, sent


def frames_for(sent, message_id):
    return [p for p in sent if p and p[0] == message_id]


def test_idle_link_sends_no_repeated_state():
    """Idle inputs must not occupy the shared radio channel.

    Only the first cycle sends (the initial state, plus the initial auto-state
    edge and its burst).  After that every idle stream is silent.
    """
    link, sent = capture_link()
    station = make_station(make_gamepads(), link)
    for _ in range(RELEASE_BURST_FRAMES + 3):
        station.cycle()
    before = len(sent)
    for _ in range(50):
        station.cycle()
    assert len(sent) == before
    link.close()


def test_disconnected_spacemouse_is_hidden_from_the_display():
    """The devices panel must not show an unplugged SpaceMouse as zeros."""
    link, sent = capture_link()
    station = make_station(make_gamepads(), link)
    station.spacemouse = SimpleNamespace(
        get_state=lambda: dict.fromkeys(CONSTANTS.SPACEMOUSE.ALL_AXES, 0),
        is_connected=lambda: False)
    assert station.cycle()["spacemouse"] is None
    link.close()


def test_release_sends_zero_burst_then_goes_quiet():
    """A released stick publishes explicit zero drive, then stops sending.

    The chassis latches the last drive command, so the release itself must
    reach it.  The basestation sends the neutral state for a short burst, then
    goes quiet so an autonomous drive source is not fought by neutral frames.
    """
    pads = make_gamepads()
    pads.drive_speed = 100
    link, sent = capture_link()
    station = make_station(pads, link)

    station.cycle()
    assert len(frames_for(sent, MSG.XBOX_ID)) == 1

    pads.handle_event(XBOX, "ABS_Y", 32767)
    station.cycle()
    station.cycle()
    assert len(frames_for(sent, MSG.XBOX_ID)) == 3
    held = ENCODER.decode_data(frames_for(sent, MSG.XBOX_ID)[-1])[0]
    assert held[AXIS_LY] > 0.0

    pads.handle_event(XBOX, "ABS_Y", 0)
    for _ in range(RELEASE_BURST_FRAMES + 3):
        station.cycle()
    neutral = [ENCODER.decode_data(p)[0]
               for p in frames_for(sent, MSG.XBOX_ID)[3:]]
    assert len(neutral) == RELEASE_BURST_FRAMES
    assert all(f[AXIS_LY] == 0.0 and f[AXIS_RY] == 0.0 for f in neutral)
    link.close()


def test_spacepilot_button_press_reaches_the_arm_state():
    """The control loop feeds SpacePilot button edges into the key map."""
    keyboard = Keyboard()
    keyboard._release_debounce = 0.0
    keyboard.set_mode("arm")
    link, sent = capture_link()
    station = make_station(make_gamepads(), link, keyboard=keyboard)
    station.spacemouse = SimpleNamespace(
        get_state=lambda: {"buttons": 1},  # SpacePilot button 1
        is_connected=lambda: True)

    station.cycle()
    frames = frames_for(sent, MSG.ARM_STATE_ID)
    assert frames
    states = [ENCODER.decode_data(frame)[0] for frame in frames]
    assert any(state["toggle_joint_lock_0"] == JUST_PRESSED
               for state in states)
    link.close()


def test_arm_edge_once_held_streams_release_bursts():
    """Press edges go out once, held jogs stream, and releases are repeated.

    The rover acts on the just-pressed edge, so re-sending it would toggle
    twice.  A held action must keep streaming or the gripper jog times out.
    """
    keyboard = Keyboard()
    keyboard._release_debounce = 0.0
    keyboard.set_mode("arm")
    link, sent = capture_link()
    station = make_station(make_gamepads(), link, keyboard=keyboard)

    keyboard.press_arm("flip")
    station.cycle()
    edges = [ENCODER.decode_data(p)[0] for p in frames_for(sent, MSG.ARM_STATE_ID)]
    assert edges and edges[-1]["flip"] == 1
    keyboard.release_arm("flip")
    for _ in range(RELEASE_BURST_FRAMES + 2):
        station.cycle()

    link_frames = len(frames_for(sent, MSG.ARM_STATE_ID))
    keyboard.press_arm("gripper_up")
    for _ in range(4):
        station.cycle()
    held = [ENCODER.decode_data(p)[0]
            for p in frames_for(sent, MSG.ARM_STATE_ID)[link_frames:]]
    assert len(held) >= 4
    assert all(f["gripper_up"] != 0 for f in held[-4:])

    before = len(frames_for(sent, MSG.ARM_STATE_ID))
    keyboard.release_arm("gripper_up")
    for _ in range(10):
        station.cycle()
    after = len(frames_for(sent, MSG.ARM_STATE_ID)) - before
    assert after == RELEASE_BURST_FRAMES + 1  # JUST_RELEASED + burst of idle
    link.close()


def test_operator_enter_pulse_reaches_the_wire():
    """Three completed Enter clicks emit one re-arm pulse and a release."""
    keyboard = Keyboard()
    keyboard._release_debounce = 0.0
    keyboard.set_mode("nothing")  # no module selected: Enter still works
    link, sent = capture_link()
    station = make_station(make_gamepads(), link, keyboard=keyboard)

    keyboard.press_operator("enter")
    keyboard.release_operator("enter")
    station.cycle()
    frames = [ENCODER.decode_data(p)[0]
              for p in frames_for(sent, MSG.OPERATOR_ID)]
    assert frames[-1]["enter"] == NOT_PRESSED  # one click is not enough

    keyboard.press_operator("enter")
    keyboard.release_operator("enter")
    keyboard.press_operator("enter")
    keyboard.release_operator("enter")
    station.cycle()
    frames = [ENCODER.decode_data(p)[0]
              for p in frames_for(sent, MSG.OPERATOR_ID)]
    assert frames[-1]["enter"] == JUST_PRESSED

    station.cycle()
    frames = [ENCODER.decode_data(p)[0]
              for p in frames_for(sent, MSG.OPERATOR_ID)]
    assert frames[-1]["enter"] == JUST_RELEASED

    for _ in range(RELEASE_BURST_FRAMES + 2):
        station.cycle()
    frames = [ENCODER.decode_data(p)[0]
              for p in frames_for(sent, MSG.OPERATOR_ID)]
    assert frames[-1]["enter"] == NOT_PRESSED
    link.close()


def test_auto_state_change_is_sent_then_repeated_briefly():
    pads = make_gamepads()
    link, sent = capture_link()
    station = make_station(pads, link)
    for _ in range(RELEASE_BURST_FRAMES + 3):
        station.cycle()
    settled = len(frames_for(sent, MSG.AUTO_STATE_ID))
    for _ in range(RELEASE_BURST_FRAMES + 5):
        station.cycle()
    assert len(frames_for(sent, MSG.AUTO_STATE_ID)) == settled

    pads.auto_state = pads.auto_state + 1
    station.cycle()
    for _ in range(RELEASE_BURST_FRAMES + 5):
        station.cycle()
    changed = frames_for(sent, MSG.AUTO_STATE_ID)[settled:]
    assert len(changed) == RELEASE_BURST_FRAMES + 1
    assert all(ENCODER.decode_data(p)[0]["auto_state"] == pads.auto_state
               for p in changed)
    link.close()


def test_repeated_device_manager_keeps_type_codes():
    """inputs 0.5 drains EVENT_MAP's type_codes generator on first use.

    The hotplug monitors rebuild DeviceManager every 0.5 s; without the
    repair in basestation/__init__.py the second one has an empty
    type_codes and get_typecode('LED') raises KeyError on Linux.
    """
    inputs = pytest.importorskip("inputs")
    for _ in range(3):
        assert inputs.DeviceManager().get_typecode("LED") == 0x11
