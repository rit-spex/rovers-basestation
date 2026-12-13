# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : keyboard.py
# purpose       : read keyboard keys for the active basestation mode
#                 (life detection or arm control)
# created on    : 7/12/2026 - Ryan
# last modified : 10/31/2026
# ------------------------------------------------------------------
"""Keyboard input for basestation modes.

Life Detection mode uses the original life-detection key map.  Arm mode
is based on the bindings from ``invKin202627/src/interfaces/gui_constants.py``
for the actions that make sense on the rover.  Camera and test-overlay
keys stay local to the arm GUI and are not sent.

Life keys carry a press state the rover consumes:
    0 = not pressed, 1 = just pressed, 2 = held, 3 = just released
get_life_state() returns the current snapshot and advances 1 -> 2 and 3 -> 0.

Arm actions are edge-triggered on the rover, but the basestation owns the
key map and sends each action's press state (0-3) instead of a key
bitmask, so the rover only acts on "just pressed".

SpacePilot buttons are bridged through the same key handler: number
buttons 1-6, Shift, Top/Front, Esc, and 3D Lock behave exactly like the
matching keyboard keys in whichever mode is active.

In Life Detection mode the number keys 1-9 and 0 run pumps 1-10 at full
output while held and release them to zero.

In Arm mode the Left/Right keys jog the arm base by synthesizing
SpaceMouse axes, while Up/Down drive the gripper.  PageUp/PageDown are
reserved for cycling the basestation pages.

Enter is a global operator key: it is read in every mode and re-arms the
rover after a latched heartbeat E-STOP; it takes three completed
press-and-release clicks.
Escape is a global hold-to-mute key: while it is down the basestation drops
all outbound frames (including heartbeats) but keeps receiving telemetry;
releasing resumes normal sending.

Key releases are debounced for 50 ms because some USB/wireless keyboards
emit spurious release+press pairs while a key is physically held.

Reads globally via the ``inputs`` library; when that cannot capture keys
(typical on dev laptops), bind_tkinter() makes the GUI window a fallback
input source.
"""

import logging
import sys
import threading
import time

log = logging.getLogger(__name__)

try:
    import inputs
except Exception:
    inputs = None

NOT_PRESSED, JUST_PRESSED, HELD, JUST_RELEASED = 0, 1, 2, 3

# inputs key code -> protocol signal name (see protocol.yaml "life_state")
LIFE_KEY_MAP = {
    "KEY_Q": "scooper_arm_1_fwd",
    "KEY_A": "scooper_arm_1_rev",
    "KEY_F": "scooper_arm_2_fwd",
    "KEY_G": "scooper_arm_2_rev",
    "KEY_T": "scooper_lift_1_up",
    "KEY_Y": "scooper_lift_1_down",
    "KEY_U": "scooper_lift_2_up",
    "KEY_I": "scooper_lift_2_down",
    "KEY_E": "auger_fwd",
    "KEY_D": "auger_rev",
    "KEY_W": "auger_lift_up",
    "KEY_S": "auger_lift_down",
    "KEY_H": "auger_lift_home",
    "KEY_O": "wiper_cw",
    "KEY_P": "wiper_ccw",
    "KEY_K": "wiper_home",
    "KEY_R": "carousel_next",
    "KEY_J": "carousel_prev",
    "KEY_L": "carousel_home",
    "KEY_1": "pump_1_run",
    "KEY_2": "pump_2_run",
    "KEY_3": "pump_3_run",
    "KEY_4": "pump_4_run",
    "KEY_5": "pump_5_run",
    "KEY_6": "pump_6_run",
    "KEY_7": "pump_7_run",
    "KEY_8": "pump_8_run",
    "KEY_9": "pump_9_run",
    "KEY_0": "pump_10_run",
    "KEY_B": "heater_toggle",
    "KEY_V": "halogen_toggle",
    "KEY_Z": "spec_test",
    "KEY_X": "spec_dark",
    "KEY_C": "spec_abort",
    "KEY_F1": "spec_profile_next",
}
# Keypad digits mirror the top-row 1-0 pump keys.
for _number in range(1, 10):
    LIFE_KEY_MAP[f"KEY_KP{_number}"] = f"pump_{_number}_run"
LIFE_KEY_MAP["KEY_KP0"] = "pump_10_run"

# Full wire order for the life_state message.
LIFE_ACTIONS = (
    "scooper_arm_1_fwd",
    "scooper_arm_1_rev",
    "scooper_arm_2_fwd",
    "scooper_arm_2_rev",
    "scooper_lift_1_up",
    "scooper_lift_1_down",
    "scooper_lift_2_up",
    "scooper_lift_2_down",
    "auger_fwd",
    "auger_rev",
    "auger_lift_up",
    "auger_lift_down",
    "auger_lift_home",
    "wiper_cw",
    "wiper_ccw",
    "wiper_home",
    "carousel_next",
    "carousel_prev",
    "carousel_home",
    "pump_1_run",
    "pump_2_run",
    "pump_3_run",
    "pump_4_run",
    "pump_5_run",
    "pump_6_run",
    "pump_7_run",
    "pump_8_run",
    "pump_9_run",
    "pump_10_run",
    "heater_toggle",
    "halogen_toggle",
    "spec_profile_next",
    "spec_dark",
    "spec_test",
    "spec_abort",
)

LIFE_SIGNALS = list(LIFE_ACTIONS)
LIFE_KEYS = {}
for _code, _signal in LIFE_KEY_MAP.items():
    _label = _code.removeprefix("KEY_").lower()
    # Prefer the top-row key when a signal also has a keypad binding.
    if (_signal not in LIFE_KEYS
            or (LIFE_KEYS[_signal].startswith("kp")
                and not _label.startswith("kp"))):
        LIFE_KEYS[_signal] = _label

# tkinter keysym -> signal name, for the GUI fallback.  Tk spells keypad
# digits ``KP_1``; the evdev names use ``KEY_KP1``.
TK_LIFE_KEY_MAP = {
    code.removeprefix("KEY_").lower(): sig
    for code, sig in LIFE_KEY_MAP.items() if not code.startswith("KEY_KP")
}
TK_LIFE_KEY_MAP.update(
    {f"kp_{number}": f"pump_{number}_run" for number in range(1, 10)})
TK_LIFE_KEY_MAP["kp_0"] = "pump_10_run"

# ---------------------------------------------------------------------------
# Arm keyboard actions (invKin202627 bindings, rover-relevant subset)
# ---------------------------------------------------------------------------
# Wire actions are sent over the XBee link as per-action press states.
# Local actions stay on the basestation and are expanded by app.py before
# anything is put on the wire.
ARM_WIRE_ACTIONS = (
    "flip",
    "home",
    # Kept on the wire for protocol compatibility, but no key is bound:
    # position is the implicit basestation control mode.
    "position_drive",
    # Kept on the wire for protocol compatibility, but no key is bound:
    # the basestation only exposes position-based arm control now.
    "joint_drive",
    "pnp_normal",
    "toggle_planar",
    "guide_orientation",
    "toggle_position_lock",
    "toggle_orientation_lock",
    "toggle_joint_lock:0",
    "toggle_joint_lock:1",
    "toggle_joint_lock:2",
    "toggle_joint_lock:3",
    "toggle_joint_lock:4",
    "home_joint:0",
    "home_joint:1",
    "home_joint:2",
    "home_joint:3",
    "home_joint:4",
    "gripper_up",
    "gripper_down",
    "solenoid_strike",
    # Appended in protocol.yaml order.
    "rest",
    "zenith",
    "cobot",
    "typing",
    "calibration",
)
# Basestation-only pseudo-actions.  They still use the same press-state
# machine for keys/display, but are never encoded into arm_state.
ARM_LOCAL_ACTIONS = ("lock_all_joints",)
ARM_ACTIONS = ARM_WIRE_ACTIONS + ARM_LOCAL_ACTIONS
# Per-action wire signal name. Colons are not legal in ROS topic names,
# so the numbered actions use an underscore on the wire.
ARM_STATE_SIGNALS = {action: action.replace(":", "_")
                     for action in ARM_WIRE_ACTIONS}

ARM_KEY_MAP = {
    "KEY_F": "flip",
    "KEY_H": "home",
    "KEY_V": "pnp_normal",
    "KEY_P": "toggle_planar",
    "KEY_G": "guide_orientation",
    # I and O are the target-lock toggles; L only locks every joint.
    "KEY_I": "toggle_position_lock",
    "KEY_O": "toggle_orientation_lock",
    "KEY_L": "lock_all_joints",
    "KEY_S": "solenoid_strike",
    # Straight-up test pose, matching the rover's Z key.
    "KEY_Z": "zenith",
    # Toggle compliant manual guidance (co-bot).
    "KEY_C": "cobot",
    # Toggle automatic keyboard typing.
    "KEY_T": "typing",
    # Start/stop the gravity-model calibration sequence.
    "KEY_Q": "calibration",
    # Placeholder for the future Rest mode; the rover decides what to do.
    "KEY_R": "rest",
    "KEY_UP": "gripper_up",
    "KEY_DOWN": "gripper_down",
}
ARM_NUMBER_MAP = {
    "KEY_1": 0, "KEY_2": 1, "KEY_3": 2, "KEY_4": 3, "KEY_5": 4,
    "KEY_KP1": 0, "KEY_KP2": 1, "KEY_KP3": 2, "KEY_KP4": 3, "KEY_KP5": 4,
}
ARM_KEYS = {action: code.removeprefix("KEY_").lower()
            for code, action in ARM_KEY_MAP.items()}
for _code, _index in ARM_NUMBER_MAP.items():
    _label = _code.removeprefix("KEY_").lower()
    ARM_KEYS.setdefault(f"toggle_joint_lock:{_index}", _label)
    ARM_KEYS.setdefault(f"home_joint:{_index}", f"shift+{_label}")

# tkinter fallback maps
TK_ARM_KEY_MAP = {code.removeprefix("KEY_").lower(): action
                  for code, action in ARM_KEY_MAP.items()}
TK_ARM_NUMBER_MAP = {
    "1": 0, "2": 1, "3": 2, "4": 3, "5": 4,
    "kp_1": 0, "kp_2": 1, "kp_3": 2, "kp_4": 3, "kp_5": 4,
}
# Shift+number keysyms as delivered by tkinter.
TK_ARM_SHIFT_NUMBER_MAP = {
    "exclam": 0, "at": 1, "numbersign": 2, "dollar": 3, "percent": 4,
}

# Arrow/nav keys synthesize SpaceMouse axes so they can jog the arm while
# held.  Up/Down are gripper actions (in ARM_KEY_MAP above), not jog keys.
# The rover already consumes these axes for both drive modes, so no
# protocol change is needed.
JOG_MAGNITUDE = 60
ARM_JOG_KEYS = {
    "KEY_LEFT": ("rz", 1),
    "KEY_RIGHT": ("rz", -1),
}
TK_ARM_JOG_KEYS = {
    "left": ("rz", 1),
    "right": ("rz", -1),
}
# Arrow keys that the GUI fallback must not steal from text widgets.
TK_NAV_KEYS = frozenset(TK_ARM_JOG_KEYS) | {"up", "down"}

# SpacePilot (046d:c625) buttons feed the same key handler as the physical
# keyboard, so number and Shift behave exactly like their keyboard
# counterparts: life pumps, arm joint locks, and Shift+number homing.
# The Top and Front view buttons act as Up/Down, which drive the gripper
# in Arm mode.  Esc is hold-to-mute and 3D Lock is the L lock-all key.
SPACEPILOT_BUTTON_KEYS = {
    0: "KEY_1",
    1: "KEY_2",
    2: "KEY_3",
    3: "KEY_4",
    4: "KEY_5",
    5: "KEY_6",
    6: "KEY_UP",       # Top (T)
    9: "KEY_DOWN",     # Front (F)
    10: "KEY_ESC",     # Esc (hold to mute transmission)
    12: "KEY_LEFTSHIFT",
    19: "KEY_L",       # 3D Lock: lock all joints in Arm mode
}
SPACEPILOT_BUTTON_MASK = 0xFFFFFF
SPACEPILOT_SHIFT_BIT = 12
# Apply the modifier before keys pressed in the same report, and release
# modified keys before the modifier.
SPACEPILOT_PRESS_ORDER = (12, 0, 1, 2, 3, 4, 5, 6, 9, 10, 19)
SPACEPILOT_RELEASE_ORDER = (0, 1, 2, 3, 4, 5, 6, 9, 10, 19, 12)

# Operator keys are global: they stay active in every module mode.  Enter
# clears a latched rover E-STOP, so it must not depend on the life/arm maps.
# It only fires after three complete press-and-release clicks.
OPERATOR_SIGNALS = ("enter",)
OPERATOR_TRIPLE_CLICK_SIGNALS = ("enter",)
OPERATOR_CLICK_COUNT = 3
OPERATOR_CLICK_WINDOW_SEC = 1.5
OPERATOR_KEY_MAP = {
    "KEY_ENTER": "enter",
    "KEY_KPENTER": "enter",
}
TK_OPERATOR_KEY_MAP = {
    "return": "enter",
    "kp_enter": "enter",
}

RELEASE_DEBOUNCE_SECONDS = 0.05


class Keyboard:
    """Background keyboard reader with mode-aware press-state tracking."""

    def __init__(self, on_disconnect=None):
        self._on_disconnect = on_disconnect
        self._lock = threading.Lock()
        self._mode = "life"
        self._life_state = self.life_zero_state()
        self._life_down = dict.fromkeys(LIFE_SIGNALS, False)
        # signal -> monotonic time release was seen
        self._life_pending_release = {}
        self._arm_down = set()
        self._arm_pending = set()
        self._arm_state = dict.fromkeys(ARM_ACTIONS, NOT_PRESSED)
        self._arm_release_at = {}  # action -> monotonic time release was seen
        # Actions held down when the mode changes.  They are reported as
        # JUST_RELEASED on the next arm snapshot even though arm mode has
        # already been left, so a hold-to-run action cannot stay latched.
        self._arm_exit_releases = set()
        # Global operator keys are tracked separately so a mode change never
        # drops an in-flight re-arm press.
        self._operator_state = dict.fromkeys(OPERATOR_SIGNALS, NOT_PRESSED)
        self._operator_down = dict.fromkeys(OPERATOR_SIGNALS, False)
        self._operator_armed = dict.fromkeys(OPERATOR_SIGNALS, False)
        self._operator_clicks = {signal: [] for signal in OPERATOR_SIGNALS}
        self._operator_release_at = {}
        self._operator_pending = set()
        self._operator_release_pending = set()
        self._jog_axes = {}
        self._shift_down = False
        self._spacepilot_buttons = 0
        self._present = False       # a physical keyboard is enumerated
        self._tk_active = False     # the GUI fallback has produced input
        self._keyboard_device = None  # held evdev reader, not the global manager
        self._stop = threading.Event()
        self._release_debounce = RELEASE_DEBOUNCE_SECONDS
        # Hold-to-mute sources: Esc is live from the evdev reader and the
        # Tk fallback, plus the on-screen Esc keycap.  Keeping them separate
        # means one source releasing cannot unmute while another still holds.
        self._comms_mutes = set()
        self.on_comms_mute = lambda _muted: None

    @staticmethod
    def life_zero_state() -> dict:
        return dict.fromkeys(LIFE_SIGNALS, NOT_PRESSED)

    @staticmethod
    def key_for_life(signal: str) -> str:
        """Key letter bound to a life-detection signal, for display."""
        return LIFE_KEYS.get(signal, "?")

    @staticmethod
    def key_for_arm(action: str) -> str:
        """Key bound to an arm action, for display."""
        return ARM_KEYS.get(action, "?")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self):
        if inputs is None:
            log.warning("inputs library unavailable - keyboard limited to GUI window")
            return
        # Global key capture only on Linux (the Pi). On Windows the inputs
        # library spawns a non-daemon child process for it that hangs the
        # interpreter at exit; the tkinter fallback covers dev machines.
        if sys.platform.startswith("linux"):
            threading.Thread(target=self._read_loop, daemon=True,
                             name="keyboard-reader").start()
        threading.Thread(target=self._monitor, daemon=True,
                         name="keyboard-monitor").start()

    def stop(self):
        self._stop.set()
        self._on_disconnect = None

    def is_connected(self) -> bool:
        with self._lock:
            return self._present or self._tk_active

    def set_mode(self, mode: str):
        """Select which key map is active: life, arm, or neither."""
        with self._lock:
            if mode == self._mode:
                return
            if self._mode == "arm":
                # Preserve held actions so the next snapshot can send their
                # key-ups even though the arm key map is no longer active.
                # A press still pending was never sent, so it needs no
                # matching release.
                self._arm_exit_releases.update(
                    action for action in self._arm_down
                    if action not in self._arm_pending)
            self._mode = mode
            self._release_all_held_locked()
            self._reset_life_locked()
            self._reset_arm_locked()
            # Keep a held SpacePilot Shift across a mode change.
            self._shift_down = bool(
                self._spacepilot_buttons & (1 << SPACEPILOT_SHIFT_BIT))

    def get_life_state(self) -> dict:
        """Snapshot the life-detection key states and advance transients."""
        with self._lock:
            self._commit_life_releases()
            if self._mode != "life":
                return self.life_zero_state()
            snapshot = dict(self._life_state)
            for signal in LIFE_SIGNALS:
                if self._life_state[signal] == JUST_PRESSED:
                    self._life_state[signal] = HELD
                elif self._life_state[signal] == JUST_RELEASED:
                    self._life_state[signal] = NOT_PRESSED
            return snapshot

    def get_arm_state(self, include_local: bool = False) -> dict:
        """Snapshot the per-action arm press states and advance transients.

        Each action uses the same 0-3 encoding as the life-detection keys:
        not pressed, just pressed, held, just released.  The rover acts
        only on "just pressed", so it never needs the key map.

        Local actions (``lock_all_joints``) are omitted by default because
        they must never be encoded into ``arm_state``.  Pass
        ``include_local=True`` only for the basestation's own expansion.
        """
        with self._lock:
            self._commit_arm_releases()
            if self._arm_exit_releases:
                state = dict.fromkeys(
                    ARM_STATE_SIGNALS.values(), NOT_PRESSED)
                for action in self._arm_exit_releases:
                    signal = ARM_STATE_SIGNALS.get(action)
                    if signal is not None:
                        state[signal] = JUST_RELEASED
                self._arm_exit_releases.clear()
                if include_local:
                    state.update(
                        dict.fromkeys(ARM_LOCAL_ACTIONS, NOT_PRESSED))
                return state
            if self._mode != "arm":
                self._arm_pending.clear()
                self._arm_state = dict.fromkeys(ARM_ACTIONS, NOT_PRESSED)
                state = dict.fromkeys(ARM_STATE_SIGNALS.values(), NOT_PRESSED)
                if include_local:
                    state.update(dict.fromkeys(ARM_LOCAL_ACTIONS, NOT_PRESSED))
                return state

            snapshot = dict(self._arm_state)
            # A tap shorter than one control cycle must still report a press.
            for action in self._arm_pending:
                snapshot[action] = JUST_PRESSED
            self._arm_pending.clear()

            for action in ARM_ACTIONS:
                if self._arm_state[action] == JUST_PRESSED:
                    self._arm_state[action] = HELD
                elif self._arm_state[action] == JUST_RELEASED:
                    self._arm_state[action] = NOT_PRESSED

            state = {
                ARM_STATE_SIGNALS[action]: snapshot[action]
                for action in ARM_WIRE_ACTIONS
            }
            if include_local:
                state.update({
                    action: snapshot[action] for action in ARM_LOCAL_ACTIONS
                })
            return state

    def get_operator_state(self) -> dict:
        """Snapshot global operator keys and advance their transients.

        These keys are mode-independent.  ``enter`` uses the same 0-3 press
        state as the arm actions, so the rover can act on the press edge and
        retry while the key is held.  It only enters that state after three
        complete press-and-release clicks inside ``OPERATOR_CLICK_WINDOW_SEC``.
        Releases are debounced so keyboard auto-repeat cannot supply extra
        clicks.
        """
        with self._lock:
            self._commit_operator_releases()
            snapshot = dict(self._operator_state)
            # A tap shorter than one control cycle must still report a press.
            for signal in self._operator_pending:
                snapshot[signal] = JUST_PRESSED
            self._operator_pending.clear()

            for signal in OPERATOR_SIGNALS:
                if self._operator_state[signal] == JUST_PRESSED:
                    self._operator_state[signal] = HELD
                elif self._operator_state[signal] == JUST_RELEASED:
                    self._operator_state[signal] = NOT_PRESSED

            # A release that arrived before its press was reported goes out
            # on the next snapshot.
            for signal in self._operator_release_pending:
                self._operator_state[signal] = JUST_RELEASED
            self._operator_release_pending.clear()
            return snapshot

    def press_operator(self, signal: str):
        """Simulated operator-key press for the on-screen keyboard."""
        with self._lock:
            self._tk_active = True
            self._press_operator(signal)

    def release_operator(self, signal: str):
        """Simulated operator-key release for the on-screen keyboard."""
        with self._lock:
            self._tk_active = True
            self._release_operator(signal)

    def press_comms_mute(self, source: str = "keyboard"):
        """Hold transmission off for one Esc source."""
        with self._lock:
            self._set_comms_mute(source, True)

    def release_comms_mute(self, source: str = "keyboard"):
        """Release one Esc source; transmission resumes when none are held."""
        with self._lock:
            self._set_comms_mute(source, False)

    def arm_pressed(self) -> dict:
        """Per-action pressed state, for the basestation display."""
        with self._lock:
            self._commit_arm_releases()
            active = self._arm_down if self._mode == "arm" else ()
            return {action: action in active for action in ARM_ACTIONS}

    def release_all_arm(self):
        with self._lock:
            self._reset_arm_locked()

    def jog_axes(self) -> dict:
        """Signed SpaceMouse axes synthesized by held jog keys."""
        with self._lock:
            if self._mode != "arm":
                return {}
            return dict(self._jog_axes)

    def press_jog(self, axis: str, sign: int):
        """Simulated jog-key press for the on-screen keyboard."""
        with self._lock:
            self._tk_active = True
            self._press_jog(axis, sign)

    def release_jog(self, axis: str, sign: int):
        """Simulated jog-key release for the on-screen keyboard."""
        with self._lock:
            self._tk_active = True
            self._release_jog(axis, sign)

    def press_arm(self, action: str):
        """Simulated arm-key press for the on-screen keyboard."""
        with self._lock:
            self._tk_active = True
            self._arm_press(action)

    def release_arm(self, action: str):
        """Simulated arm-key release for the on-screen keyboard."""
        with self._lock:
            self._tk_active = True
            self._arm_key_release(action)

    def set_spacepilot_buttons(self, buttons):
        """Bridge a SpacePilot button mask to the keyboard key maps.

        Number buttons 1-6, Shift, Top/Front, Esc, and 3D Lock are
        translated to the matching keyboard codes, so the active mode decides
        what they do instead of a second binding table living here.
        """
        buttons = int(buttons or 0) & SPACEPILOT_BUTTON_MASK
        with self._lock:
            changed = self._spacepilot_buttons ^ buttons
            self._spacepilot_buttons = buttons
            if not changed:
                return
            self._tk_active = True
            for bit in SPACEPILOT_RELEASE_ORDER:
                if changed & (1 << bit) and not (buttons & (1 << bit)):
                    self._handle_key_locked(
                        SPACEPILOT_BUTTON_KEYS[bit], False,
                        source="spacepilot")
            for bit in SPACEPILOT_PRESS_ORDER:
                if changed & (1 << bit) and buttons & (1 << bit):
                    self._handle_key_locked(
                        SPACEPILOT_BUTTON_KEYS[bit], True,
                        source="spacepilot")

    def bind_tkinter(self, root):
        """Use the GUI window as a fallback key source when focused."""
        root.bind("<KeyPress>", self._on_tk_event(pressed=True))
        root.bind("<KeyRelease>", self._on_tk_event(pressed=False))
        # If focus leaves while Esc is held, the release event never
        # arrives; clear the Tk hold so transmission cannot stick off.
        root.bind("<FocusOut>", self._on_tk_focus_out, add="+")

    # ------------------------------------------------------------------
    # State machine
    # ------------------------------------------------------------------

    def _set_comms_mute(self, source: str, muted: bool):
        """Update one Esc source and notify only on a combined edge."""
        was_muted = bool(self._comms_mutes)
        if muted:
            self._comms_mutes.add(source)
        else:
            self._comms_mutes.discard(source)
        now_muted = bool(self._comms_mutes)
        if now_muted != was_muted:
            self.on_comms_mute(now_muted)

    def _reset_life_locked(self):
        self._life_state = self.life_zero_state()
        self._life_down = dict.fromkeys(LIFE_SIGNALS, False)
        self._life_pending_release.clear()

    def _reset_arm_locked(self):
        self._arm_down.clear()
        self._arm_pending.clear()
        self._arm_release_at.clear()
        self._arm_state = dict.fromkeys(ARM_ACTIONS, NOT_PRESSED)
        self._jog_axes.clear()

    def _release_all_held_locked(self):
        """Queue releases for every held key before the input source is lost.

        A focus change, device unplug, or mode change can swallow a key-up.
        Reporting the releases keeps the rover from holding an action on a
        key the operator no longer has down.
        """
        for action in list(self._arm_down):
            if action in self._arm_pending:
                # The press never reached the rover, so there is no edge to
                # release.  Drop it instead of sending a lone key-up.
                self._arm_pending.discard(action)
                self._arm_down.discard(action)
                self._arm_state[action] = NOT_PRESSED
                self._arm_release_at.pop(action, None)
            else:
                self._arm_key_release(action)
        for signal, down in list(self._life_down.items()):
            if not down:
                continue
            if self._life_state[signal] == JUST_PRESSED:
                self._life_state[signal] = NOT_PRESSED
                self._life_down[signal] = False
                self._life_pending_release.pop(signal, None)
            else:
                self._release_life(signal)
        for signal, down in list(self._operator_down.items()):
            if not down:
                continue
            if signal in self._operator_pending:
                self._operator_pending.discard(signal)
                self._operator_state[signal] = NOT_PRESSED
                self._operator_release_at.pop(signal, None)
            else:
                self._release_operator(signal)
            self._operator_armed[signal] = False
            self._operator_clicks[signal].clear()
        self._jog_axes.clear()
        self._shift_down = False

    def _commit_life_releases(self):
        now = time.monotonic()
        for signal, seen_at in list(self._life_pending_release.items()):
            if now - seen_at >= self._release_debounce:
                del self._life_pending_release[signal]
                if self._life_down[signal]:
                    self._life_state[signal] = JUST_RELEASED
                    self._life_down[signal] = False

    def _press_life(self, signal):
        # a fresh press cancels a bouncy release
        self._life_pending_release.pop(signal, None)
        if not self._life_down[signal]:
            self._life_state[signal] = JUST_PRESSED
            self._life_down[signal] = True

    def _release_life(self, signal):
        if self._life_down[signal]:
            self._life_pending_release[signal] = time.monotonic()

    def _arm_press(self, action):
        self._arm_release_at.pop(action, None)  # cancels a bouncy release
        if action not in self._arm_down:
            self._arm_state[action] = JUST_PRESSED
            self._arm_pending.add(action)
        self._arm_down.add(action)

    def _arm_release(self, action):
        if action in self._arm_down:
            self._arm_release_at[action] = time.monotonic()

    def _commit_arm_releases(self):
        """Drop arm actions whose release has been stable for the debounce.

        Some USB/wireless keyboards emit a spurious release+press while a
        key is physically held.  Releasing immediately would make the rover
        see a falling then rising edge and run a toggle twice.  Holding the
        action for one debounce window absorbs the bounce.
        """
        now = time.monotonic()
        for action, seen_at in list(self._arm_release_at.items()):
            if now - seen_at >= self._release_debounce:
                if action in self._arm_pending:
                    continue  # report the press before the release
                del self._arm_release_at[action]
                if action in self._arm_down:
                    self._arm_down.discard(action)
                    self._arm_state[action] = JUST_RELEASED

    def _press_operator(self, signal):
        now = time.monotonic()

        # A press this soon after a release is keyboard auto-repeat: the key
        # never actually came up, so it must not count as another click.
        if signal in self._operator_release_at:
            if now - self._operator_release_at[signal] < self._release_debounce:
                self._operator_release_at.pop(signal, None)
                return
            self._commit_operator_release(signal, now)

        if self._operator_down[signal]:
            return
        self._operator_down[signal] = True
        if signal not in OPERATOR_TRIPLE_CLICK_SIGNALS:
            self._operator_armed[signal] = True
            self._operator_state[signal] = JUST_PRESSED
            self._operator_pending.add(signal)

    def _release_operator(self, signal):
        if not self._operator_down[signal]:
            return
        # Hold the release until the debounce expires; a press in between is
        # auto-repeat and cancels it.
        self._operator_release_at[signal] = time.monotonic()

    def _commit_operator_releases(self):
        now = time.monotonic()
        for signal, seen_at in list(self._operator_release_at.items()):
            if now - seen_at >= self._release_debounce:
                self._commit_operator_release(signal, now)

    def _commit_operator_release(self, signal, now):
        self._operator_release_at.pop(signal, None)
        if not self._operator_down[signal]:
            return
        self._operator_down[signal] = False

        if signal in OPERATOR_TRIPLE_CLICK_SIGNALS:
            clicks = [seen for seen in self._operator_clicks[signal]
                      if now - seen <= OPERATOR_CLICK_WINDOW_SEC]
            clicks.append(now)
            if len(clicks) < OPERATOR_CLICK_COUNT:
                self._operator_clicks[signal] = clicks
                return
            self._operator_clicks[signal] = []
            # A completed triple-click emits a synthetic press/release pulse.
            self._operator_state[signal] = JUST_PRESSED
            self._operator_pending.add(signal)
            self._operator_release_pending.add(signal)
            return

        if not self._operator_armed[signal]:
            return
        self._operator_armed[signal] = False
        if signal in self._operator_pending:
            # Report the press first; get_operator_state emits the release.
            self._operator_release_pending.add(signal)
        else:
            self._operator_state[signal] = JUST_RELEASED

    def _press_jog(self, axis, sign):
        self._jog_axes[axis] = JOG_MAGNITUDE * sign

    def _release_jog(self, axis, sign):
        if self._jog_axes.get(axis) == JOG_MAGNITUDE * sign:
            self._jog_axes.pop(axis, None)

    def _arm_key_release(self, action):
        """Release both number-key variants (lock and home)."""
        self._arm_release(action)
        if action.startswith(("toggle_joint_lock:", "home_joint:")):
            index = action.rsplit(":", 1)[1]
            self._arm_release(f"toggle_joint_lock:{index}")
            self._arm_release(f"home_joint:{index}")

    # ------------------------------------------------------------------
    # Input sources
    # ------------------------------------------------------------------

    def _open_keyboard(self):
        """Return a dedicated keyboard device, or None when absent."""
        try:
            manager = inputs.DeviceManager()
            keyboards = manager.keyboards
        except Exception:
            return None
        return keyboards[0] if keyboards else None

    def _read_loop(self):
        """Read one held keyboard device so manager rescans cannot drop keys.

        The gamepad and presence monitors rebuild ``inputs.devices`` for
        hotplug detection.  ``inputs.get_key()`` looks the keyboard up in
        that shared manager on every call, so a manager swap can land between
        a press and its release and lose the key-up.  Holding the device
        object here keeps the event stream continuous.
        """
        while not self._stop.is_set():
            device = self._keyboard_device
            if device is None:
                device = self._open_keyboard()
                self._keyboard_device = device
                if device is None:
                    self._stop.wait(0.5)
                    continue
            try:
                events = device.read()  # blocks until key events arrive
            except Exception:
                # The device went away mid-read.  Drop every held key so a
                # missing key-up cannot leave an action latched.
                with self._lock:
                    self._release_all_held_locked()
                self._keyboard_device = None
                self._stop.wait(0.5)
                continue
            for event in events or ():
                if event.ev_type != "Key":
                    continue
                # evdev state: 0 = release, 1 = press, 2 = auto-repeat.
                if event.state == 2:
                    continue
                with self._lock:
                    self._handle_key_locked(
                        event.code, event.state == 1)

    def _handle_key_locked(self, code, pressed, source="keyboard"):
        """Apply one key edge to the active mode's map.

        The evdev reader and the SpacePilot button bridge both call this,
        so a SpacePilot button follows exactly the same bindings as the
        matching keyboard key.  ``source`` only separates hold-to-mute
        presses so overlapping Esc sources release independently.
        """
        if code in ("KEY_LEFTSHIFT", "KEY_RIGHTSHIFT"):
            self._shift_down = pressed
            return
        if code == "KEY_ESC":
            # Hold to mute all transmission; release resumes it.
            self._set_comms_mute(source, pressed)
            return

        operator_signal = OPERATOR_KEY_MAP.get(code)
        if operator_signal is not None:
            if pressed:
                self._press_operator(operator_signal)
            else:
                self._release_operator(operator_signal)
            return

        if self._mode == "life":
            signal = LIFE_KEY_MAP.get(code)
            if signal is None:
                return
            if pressed:
                self._press_life(signal)
            else:
                self._release_life(signal)
        elif self._mode == "arm":
            jog = ARM_JOG_KEYS.get(code)
            if jog is not None:
                axis, sign = jog
                if pressed:
                    self._press_jog(axis, sign)
                else:
                    self._release_jog(axis, sign)
                return
            action = ARM_KEY_MAP.get(code)
            if action is None:
                index = ARM_NUMBER_MAP.get(code)
                if index is not None:
                    action = (
                        f"home_joint:{index}"
                        if self._shift_down
                        else f"toggle_joint_lock:{index}")
            if action is None:
                return
            if pressed:
                self._arm_press(action)
            else:
                self._arm_key_release(action)

    def _monitor(self):
        """Track physical keyboard presence (issues #25/#26)."""
        while not self._stop.is_set():
            present = self._scan_keyboards()
            if present is None:  # enumeration fail so keep last known state
                self._stop.wait(0.5)
                continue
            with self._lock:
                was_present = self._present
                self._present = present
                if was_present != present:
                    # Force the reader to re-acquire (or drop) its device.
                    self._keyboard_device = None
                    if not present:
                        self._release_all_held_locked()
            if was_present and not present:
                log.info("Keyboard disconnected")
                if self._on_disconnect is not None:
                    self._on_disconnect()
            self._stop.wait(0.5)

    @staticmethod
    def _scan_keyboards():
        """True/False = keyboard present; None = enumeration failed.

        A DeviceManager rebuild can fail for a bit mid hotplug and that must
        not be mistaken for the keyboard disconnecting (which mutes TX
        briefly rather than quitting the app).
        """
        try:
            # Use a private manager for the presence probe.  Reassigning the
            # shared ``inputs.devices`` here used to race the reader's
            # blocking read and drop key-up events.
            manager = inputs.DeviceManager()
            return bool(manager.keyboards)
        except Exception:
            return None

    def _on_tk_event(self, pressed):
        def _handler(event):
            with self._lock:
                if event.keysym.lower() == "escape":
                    self._set_comms_mute("tk", pressed)
                    return "break"
                operator_signal = TK_OPERATOR_KEY_MAP.get(
                    event.keysym.lower())
                if operator_signal is not None:
                    self._tk_active = True
                    if pressed:
                        self._press_operator(operator_signal)
                    else:
                        self._release_operator(operator_signal)
                    return
                if self._mode == "life":
                    signal = TK_LIFE_KEY_MAP.get(event.keysym.lower())
                    if signal is None:
                        return
                    self._tk_active = True
                    if pressed:
                        self._press_life(signal)
                    else:
                        self._release_life(signal)
                elif self._mode == "arm":
                    keysym = event.keysym.lower()
                    if keysym in TK_NAV_KEYS:
                        # Do not steal arrows while editing a spinbox or
                        # dropdown; those widgets use them for navigation.
                        try:
                            widget_class = event.widget.winfo_class()
                        except Exception:
                            widget_class = ""
                        if widget_class in ("Entry", "Spinbox", "TSpinbox",
                                            "TCombobox"):
                            return
                    jog = TK_ARM_JOG_KEYS.get(keysym)
                    if jog is not None:
                        self._tk_active = True
                        axis, sign = jog
                        if pressed:
                            self._press_jog(axis, sign)
                        else:
                            self._release_jog(axis, sign)
                        return
                    action = self._tk_arm_action(event)
                    if action is None:
                        return
                    self._tk_active = True
                    if pressed:
                        self._arm_press(action)
                    else:
                        self._arm_key_release(action)
        return _handler

    def _on_tk_focus_out(self, _event):
        with self._lock:
            self._set_comms_mute("tk", False)
            # Tk delivers no key-up after focus moves to another widget or
            # window.  Release everything it was holding instead of leaving
            # a rover action or jog latched.
            self._release_all_held_locked()

    @staticmethod
    def _tk_arm_action(event):
        keysym = event.keysym.lower()
        action = TK_ARM_KEY_MAP.get(keysym)
        if action is not None:
            return action
        index = TK_ARM_NUMBER_MAP.get(keysym)
        if index is not None:
            shifted = bool(event.state & 0x0001)
            return (f"home_joint:{index}" if shifted
                    else f"toggle_joint_lock:{index}")
        index = TK_ARM_SHIFT_NUMBER_MAP.get(keysym)
        if index is not None:
            return f"home_joint:{index}"
        return None
