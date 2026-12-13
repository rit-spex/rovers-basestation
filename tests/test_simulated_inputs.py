"""The simulated input bundle used when --sim-inputs is active."""

from types import SimpleNamespace

from basestation.pages.sim_inputs_page import SimulatorWindow
from basestation.devices.simulated_input_devices import (SimGamepads, SimKeyboard,
                                                 SimSpaceMouse,
                                                 SimulatedInputs)
from basestation.devices.spacemouse import SpaceMouse


class FakeControl:
    def __init__(self):
        self.stopped = False

    def stop(self):
        self.stopped = True


def test_bundle_exposes_the_three_devices():
    sim = SimulatedInputs()
    gamepads, spacemouse, keyboard = sim.devices
    assert isinstance(gamepads, SimGamepads)
    assert isinstance(spacemouse, SimSpaceMouse)
    assert isinstance(keyboard, SimKeyboard)
    assert sim.control is None and sim.panel is None

    control = FakeControl()
    sim.control = control
    sim.stop()
    assert control.stopped and sim.control is None


def test_bundle_can_use_the_real_spacemouse():
    sim = SimulatedInputs(real_spacemouse=True)
    assert isinstance(sim.spacemouse, SpaceMouse)
    assert not isinstance(sim.spacemouse, SimSpaceMouse)


def test_sim_gamepads_exposes_the_estop_and_raw_stick_api():
    pads = SimGamepads()
    assert pads.take_estop_reset() is False

    pads.set_stick("AXIS_LY", 1.0)
    pads.set_drive_speed(0)
    assert pads.raw_sticks()["AXIS_LY"] == 1.0
    # Drive speed 0 keeps the wire signal neutral.
    assert pads.states["xbox"]["AXIS_LY"] == 100


class _FakeKeyButton:
    def __init__(self):
        self.bindings = {}

    def unbind(self, sequence):
        self.bindings.pop(sequence, None)

    def bind(self, sequence, handler):
        self.bindings[sequence] = handler

    def configure(self, **_kwargs):
        pass


class _FakeLabel:
    def config(self, **_kwargs):
        pass


def test_on_screen_esc_keycap_holds_comms_mute():
    window = object.__new__(SimulatorWindow)
    esc = _FakeKeyButton()
    window._key_buttons = {"Esc": [esc]}
    window._keyboard_hint = _FakeLabel()
    window.window = SimpleNamespace(update_idletasks=lambda: None)
    window.keyboard = SimKeyboard()
    window._mode = "nothing"
    events = []
    window.keyboard.on_comms_mute = events.append

    window._refresh_keyboard_bindings()
    esc.bindings["<ButtonPress-1>"](None)
    esc.bindings["<ButtonRelease-1>"](None)
    assert events == [True, False]
