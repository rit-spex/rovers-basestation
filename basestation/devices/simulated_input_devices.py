# NEED TO TEST STILL, i just want to get this stuff committed, im tired


# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : simulated_input_devices.py
# purpose       : synthetic Xbox/N64/SpaceMouse/keyboard inputs and
#                 the local UDP control channel
# ------------------------------------------------------------------
"""Simulated basestation inputs (--sim-inputs).

The real readers in gamepads.py / spacemouse.py / keyboard.py talk to
evdev/HID devices. This module provides drop-in replacements with the
same small API, plus a local UDP JSON channel so the Gazebo Sim Inputs
panel can drive the same objects (keeping protocol encoding in one
place).  The tkinter controls live in pages/sim_inputs_page.py.

Enable with ``python -m basestation --sim-inputs`` (or
``BASESTATION_SIM_INPUTS=1``). The radio link itself is already
simulated over UDP by comms.Link when no XBee is present.
"""

import json
import logging
import os
import socket
import threading
from math import floor

from basestation.devices.gamepads import (AXIS_MAX, AXIS_MIN, DEADBAND,
                                  DRIVE_SPEED_DEFAULT, N64, NEUTRAL, XBOX,
                                  XBOX_STICKS, _defaults, expo_stick)
from basestation.devices.keyboard import Keyboard, LIFE_SIGNALS
from basestation.protocol import CONSTANTS, MSG
from basestation.devices.spacemouse import SpaceMouse

log = logging.getLogger(__name__)

SPACEMOUSE_AXES = CONSTANTS.SPACEMOUSE.ALL_AXES


def _clamp(value, low, high):
    return max(low, min(high, value))


class SimGamepads:
    """Gamepads-compatible object whose state comes from the GUI."""

    def __init__(self):
        self._lock = threading.Lock()
        self.states = {
            XBOX: _defaults(MSG.XBOX_ID),
            N64: _defaults(MSG.N64_ID),
        }
        self.devices = {
            "sim-xbox": {"name": "Simulated Xbox Controller", "type": XBOX},
            "sim-n64": {"name": "Simulated N64 Controller", "type": N64},
        }
        self.n64_enabled = False
        self.drive_speed = DRIVE_SPEED_DEFAULT
        self.reverse_mode = False
        self.auto_state = CONSTANTS.AUTO_STATE.MIN
        self._stick_values = {signal: 0.0 for signal in XBOX_STICKS.values()}

    # Gamepads API -----------------------------------------------------

    def snapshot(self):
        with self._lock:
            states = {
                name: dict(values) for name, values in self.states.items()
            }
            devices = dict(self.devices)
            if not self.n64_enabled:
                devices.pop("sim-n64", None)
                states[N64] = _defaults(MSG.N64_ID)
            return states, devices

    def raw_sticks(self) -> dict:
        """Stick values before drive-speed scaling (Gamepads API)."""
        with self._lock:
            return dict(self._stick_values)

    def take_estop_reset(self) -> bool:
        """Simulated controllers have no trigger triple-click re-arm."""
        return False

    def set_n64_enabled(self, enabled):
        with self._lock:
            self.n64_enabled = bool(enabled)
            if not self.n64_enabled:
                self.states[N64] = _defaults(MSG.N64_ID)

    def stop(self):
        pass

    # UI API -----------------------------------------------------------

    def set_stick(self, signal, value):
        """Set a normalized (-1..1) stick value."""
        value = _clamp(float(value), -1.0, 1.0)
        if abs(value) < DEADBAND:
            value = 0.0
        with self._lock:
            self._stick_values[signal] = value
            self._recalc_sticks_locked()

    def set_button(self, signal, pressed):
        pressed = bool(pressed)
        with self._lock:
            self.states[XBOX][signal] = pressed
        if pressed and signal == CONSTANTS.XBOX.BUTTON.LEFT_BUMPER_STR:
            self.adjust_auto_state(-1)
        elif pressed and signal == CONSTANTS.XBOX.BUTTON.RIGHT_BUMPER_STR:
            self.adjust_auto_state(1)

    def set_trigger(self, signal, pressed):
        with self._lock:
            self.states[XBOX][signal] = bool(pressed)

    def set_n64_button(self, signal, pressed):
        with self._lock:
            if not self.n64_enabled:
                return
            self.states[N64][signal] = bool(pressed)

    def set_reverse(self, reverse):
        with self._lock:
            self.reverse_mode = bool(reverse)
            self._recalc_sticks_locked()

    def set_drive_speed(self, speed):
        with self._lock:
            self.drive_speed = int(_clamp(
                speed, CONSTANTS.DRIVE_SPEED.MIN, CONSTANTS.DRIVE_SPEED.MAX))
            self._recalc_sticks_locked()

    def set_auto_state(self, state):
        with self._lock:
            self.auto_state = int(_clamp(
                state, CONSTANTS.AUTO_STATE.MIN, CONSTANTS.AUTO_STATE.MAX))

    def adjust_auto_state(self, delta):
        with self._lock:
            self.auto_state = int(_clamp(
                self.auto_state + delta,
                CONSTANTS.AUTO_STATE.MIN, CONSTANTS.AUTO_STATE.MAX))

    def _recalc_sticks_locked(self):
        multiplier = self.drive_speed / 100
        if self.reverse_mode:
            multiplier = -multiplier
        for signal, value in self._stick_values.items():
            shaped = expo_stick(value)
            converted = floor(multiplier * shaped * 100 + NEUTRAL)
            self.states[XBOX][signal] = int(_clamp(
                converted, AXIS_MIN, AXIS_MAX))


class SimSpaceMouse:
    """SpaceMouse-compatible object driven by sliders."""

    def __init__(self):
        self._lock = threading.Lock()
        self._state = dict.fromkeys(SPACEMOUSE_AXES, 0) | {"buttons": 0}

    # SpaceMouse API ---------------------------------------------------

    def start(self):
        pass

    def stop(self):
        pass

    def is_connected(self):
        return True

    def get_state(self):
        with self._lock:
            return dict(self._state)

    # UI API -----------------------------------------------------------

    def set_axis(self, name, value):
        if name not in SPACEMOUSE_AXES:
            return
        with self._lock:
            self._state[name] = int(_clamp(value, -32768, 32767))

    def set_buttons(self, buttons):
        with self._lock:
            self._state["buttons"] = int(_clamp(buttons, 0, 0xFFFFFF))

    def zero(self):
        with self._lock:
            self._state = dict.fromkeys(SPACEMOUSE_AXES, 0) | {"buttons": 0}


class SimKeyboard(Keyboard):
    """Keyboard-compatible object whose keys are GUI buttons."""

    def __init__(self):
        super().__init__(on_disconnect=None)

    def start(self):
        pass  # no evdev reader

    def stop(self):
        pass

    def is_connected(self):
        return True

    def press(self, signal):
        with self._lock:
            self._tk_active = True
            self._press_life(signal)

    def release(self, signal):
        with self._lock:
            self._tk_active = True
            self._release_life(signal)


# ---------------------------------------------------------------------------
# Local UDP control channel (used by the Gazebo Sim Inputs panel)
# ---------------------------------------------------------------------------

DEFAULT_PORT = 47813
HOST = "127.0.0.1"


class SimControlServer:
    """Receive JSON commands and apply them to a BaseStation."""

    def __init__(self, station, port=None):
        self.station = station
        self.port = int(port or os.environ.get(
            "BASESTATION_SIM_CONTROL_PORT", DEFAULT_PORT))
        self._stop = threading.Event()
        self._socket = None
        self._thread = None

    def start(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((HOST, self.port))
        sock.settimeout(0.2)
        self._socket = sock
        self._thread = threading.Thread(
            target=self._run, name="sim-control", daemon=True)
        self._thread.start()
        log.info("Sim input control listening on udp://%s:%d",
                 HOST, self.port)

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        if self._socket is not None:
            self._socket.close()
            self._socket = None

    def _run(self):
        while not self._stop.is_set():
            try:
                data, address = self._socket.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                command = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                log.warning("Ignoring malformed sim control packet")
                continue
            try:
                self._apply(command)
                self._socket.sendto(b'{"ok":true}', address)
            except Exception:
                log.exception("Sim control command failed: %s", command)

    def _apply(self, command):
        station = self.station
        gamepads = station.gamepads
        spacemouse = station.spacemouse
        keyboard = station.keyboard
        action = command.get("cmd")

        if action == "xbox_stick":
            gamepads.set_stick(command["signal"], command["value"])
        elif action == "xbox_button":
            gamepads.set_button(
                command["signal"], command.get("pressed", False))
        elif action == "xbox_trigger":
            gamepads.set_trigger(
                command["signal"], command.get("pressed", False))
        elif action == "drive_speed":
            gamepads.set_drive_speed(command["value"])
        elif action == "reverse":
            gamepads.set_reverse(command.get("value", False))
        elif action == "auto_state":
            gamepads.set_auto_state(command["value"])
        elif action == "n64_enabled":
            gamepads.set_n64_enabled(command.get("value", False))
        elif action == "n64_button":
            gamepads.set_n64_button(
                command["signal"], command.get("pressed", False))
        elif action == "spacemouse_axis":
            if hasattr(spacemouse, "set_axis"):
                spacemouse.set_axis(command["name"], command["value"])
        elif action == "spacemouse_buttons":
            if hasattr(spacemouse, "set_buttons"):
                spacemouse.set_buttons(command["value"])
        elif action == "spacemouse_zero":
            if hasattr(spacemouse, "zero"):
                spacemouse.zero()
        elif action == "mode":
            station.set_mode(command["value"])
        elif action == "key_press":
            keyboard.press(command["signal"])
        elif action == "key_release":
            keyboard.release(command["signal"])
        elif action == "arm_press":
            keyboard.press_arm(command["action"])
        elif action == "arm_release":
            keyboard.release_arm(command["action"])
        elif action == "release_all":
            for signal in LIFE_SIGNALS:
                keyboard.release(signal)
            keyboard.release_all_arm()
        elif action == "quit":
            station.request_quit()
        elif action == "ping":
            pass
        else:
            log.warning("Unknown sim control command: %s", action)


class SimulatedInputs:
    """All the fake input readers plus their control server and panel.

    ``BaseStation`` treats this as one object: ``devices`` covers the
    readers, ``start_control``/``attach``/``stop`` cover the simulation-only
    extras. Real-device setup never touches this class.
    """

    def __init__(self, real_spacemouse: bool = False):
        self.gamepads = SimGamepads()
        self.keyboard = SimKeyboard()
        # Keep the other devices simulated but read the physical
        # SpaceMouse. Reconnect silently instead of quitting the whole
        # simulation when the puck is unplugged.
        if real_spacemouse:
            self.spacemouse = SpaceMouse(on_disconnect=None)
        else:
            self.spacemouse = SimSpaceMouse()
        self.control = None
        self.panel = None

    @property
    def devices(self):
        return self.gamepads, self.spacemouse, self.keyboard

    def start_control(self, station):
        """Serve the local UDP channel used by the Gazebo panel."""
        self.control = SimControlServer(station)
        try:
            self.control.start()
        except OSError as exc:
            log.warning("Sim input control unavailable: %s", exc)
            self.control = None

    def attach(self, station, display):
        """Add the on-screen controls to the display's Sim Inputs tab."""
        page = display.sim_inputs_page
        if page is None:
            return
        self.panel = page.build(
            self.gamepads, self.spacemouse, self.keyboard)
        display.add_mode_listener(self.panel.set_mode)
        station.add_mode_listener(self.panel.set_mode)

    def stop(self):
        if self.control is not None:
            self.control.stop()
            self.control = None
