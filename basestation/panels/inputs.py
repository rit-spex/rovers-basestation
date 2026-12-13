# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : inputs.py
# purpose       : Inputs panel: connected devices and active keys
# created on    : 12/12/2026
# ------------------------------------------------------------------
"""Inputs panel for the Basestation tab."""

from basestation.devices.keyboard import HELD, JUST_PRESSED, Keyboard
from basestation.panels.base import TextPanel, set_text, text_table
from basestation.protocol import CONSTANTS

# Xbox button pairs shown as Left/Right columns in the devices panel.
XBOX_TABLE_ROWS = (
    ("A/B", CONSTANTS.XBOX.BUTTON.A_STR, CONSTANTS.XBOX.BUTTON.B_STR),
    ("X/Y", CONSTANTS.XBOX.BUTTON.X_STR, CONSTANTS.XBOX.BUTTON.Y_STR),
    ("Bumpers", CONSTANTS.XBOX.BUTTON.LEFT_BUMPER_STR,
     CONSTANTS.XBOX.BUTTON.RIGHT_BUMPER_STR),
    ("Triggers", CONSTANTS.XBOX.TRIGGER.AXIS_LT_STR,
     CONSTANTS.XBOX.TRIGGER.AXIS_RT_STR),
)
XBOX_STICK_SIGNALS = (CONSTANTS.XBOX.JOYSTICK.AXIS_LY_STR,
                      CONSTANTS.XBOX.JOYSTICK.AXIS_RY_STR)


def xbox_table(state: dict, raw_sticks=None) -> list[str]:
    """Bordered Xbox readout: stick axes then Left/Right button pairs."""
    left_stick, right_stick = XBOX_STICK_SIGNALS
    rows = [
        ("Signal", state.get(left_stick, "-"),
         state.get(right_stick, "-")),
    ]
    if raw_sticks is not None:
        rows.append((
            "Sticks",
            f"{raw_sticks.get(left_stick, 0.0):+.2f}",
            f"{raw_sticks.get(right_stick, 0.0):+.2f}",
        ))
    rows.extend(
        (label, "X" if state.get(left) else "-",
         "X" if state.get(right) else "-")
        for label, left, right in XBOX_TABLE_ROWS
    )
    return text_table(("Axis", "Left", "Right"), rows)


def spacemouse_table(state: dict) -> list[str]:
    """Bordered SpaceMouse readout with axis rows and x/y/z columns."""
    rows = (
        ("Trans", state.get("x", 0), state.get("y", 0),
         state.get("z", 0)),
        ("Rot", state.get("rx", 0), state.get("ry", 0),
         state.get("rz", 0)),
    )
    lines = text_table(("Axis", "X", "Y", "Z"), rows)
    if "buttons" in state:
        lines.append(f"    buttons: {state['buttons']}")
    return lines


def keyboard_key_lines(keys) -> list[str]:
    """Device-panel readout showing only the keys currently in use."""
    active = [str(key).upper() for key in keys if key and key != "?"]
    body = " ".join(f"[{key}]" for key in active) if active else "(none)"
    return ["Keyboard:", f"    {body}"]


def arm_keyboard_lines(arm_keys: dict) -> list[str]:
    """Device-panel readout for Arm keys that are currently held."""
    return keyboard_key_lines(
        Keyboard.key_for_arm(action)
        for action, pressed in arm_keys.items() if pressed)


def devices_content(snap: dict, module_view: str = "nothing") -> str:
    """Text for the Inputs panel."""
    lines = []
    states = snap.get("states", {})
    for info in snap.get("devices", {}).values():
        lines.append(f"{info['name']}:")
        state = states.get(info["type"], {})
        if info.get("type") == CONSTANTS.XBOX.NAME:
            lines.extend(xbox_table(state, snap.get("raw_sticks")))
        else:
            for signal, value in state.items():
                lines.append(f"    {signal}: {value}")
        lines.append("")
    if snap.get("spacemouse") is not None:
        lines.append("SpaceMouse:")
        lines.extend(spacemouse_table(snap["spacemouse"]))
        lines.append("")
    # The keyboard readout only lists keys currently in use; it never
    # spells out what each key does.
    if module_view == "life" and snap.get("keyboard") is not None:
        keys = [Keyboard.key_for_life(signal)
                for signal, state in snap["keyboard"].items()
                if state in (JUST_PRESSED, HELD)]
        lines.extend(keyboard_key_lines(keys))
        lines.append("")
    if module_view == "arm" and snap.get("arm_keyboard") is not None:
        lines.extend(arm_keyboard_lines(snap["arm_keyboard"]))
        lines.append("")
    return "\n".join(lines) if lines else "No input devices connected\n"


class InputsPanel(TextPanel):
    key = "inputs"
    title = "Inputs"

    def __init__(self, parent):
        super().__init__(parent)
        self.text.tag_configure(
            "device_title", foreground="#1c71d8", underline=True)

    def update(self, telemetry, snap, module_view="nothing"):
        content = devices_content(snap, module_view)
        set_text(self.text, content)
        self.text.tag_remove("device_title", "1.0", "end")
        for index, line in enumerate(content.splitlines(), start=1):
            if line.endswith(":") and not line.startswith(" "):
                self.text.tag_add(
                    "device_title", f"{index}.0", f"{index}.end")

    def reset(self):
        # Local input state stays useful while the rover is quiet.
        pass
