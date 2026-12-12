# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : gui_arm_elements.py
# purpose       : render the Arm module panel (joint table, pose, mode
#                 chips, error banner) and its shared text helpers
# ------------------------------------------------------------------
"""Arm-specific rendering for the basestation display.

``gui.Display`` hands the Arm telemetry to :class:`ArmPanel`, which owns
the text widget tags, the joint/pose tables, the option chips and the
command-rejection banner. Keeping it out of gui.py leaves that file with
the module routing and the non-arm panels.
"""

import logging
import time

from basestation.keyboard import Keyboard
from basestation.protocol import error_text

log = logging.getLogger(__name__)

# Arm telemetry bits (keep in sync with arm_route_planner_node.py).
ARM_FLAG_NAMES = (
    (0, "Home"),
    (1, "Flip"),
    (2, "Flipped"),
    (3, "Planar"),
    (4, "Joint"),
    (5, "PosLock"),
    (6, "OriLock"),
    (7, "Zenith"),
    (9, "Cobot"),
    (10, "Typing"),
    (11, "Calibration"),
)
ARM_MODE_SHORT = {
    0: "PNP",
    1: "PNPF",
    2: "PLAN",
    3: "HOME",
    4: "ZEN",
}
ARM_MODE_TAGS = {
    0: "mode_pnp",
    1: "mode_pnpf",
    2: "mode_planar",
    3: "mode_home",
    4: "mode_zenith",
}
ARM_OPTION_KEYS = {
    "MODE": "V/P/H",
    "PNP": "V",
    "HOME": "H",
    "FLIP": "F",
    "FLIPPED": "F",
    "PLANAR": "P",
    "ZENITH": "Z",
    "POSLOCK": "I",
    "ORILOCK": "O",
    "GUIDE": "G",
    "REST": "R",
    "GRIP": "-",
    "SOL": "S",
    "HOMING": "S+1-5",
    "COBOT": "C",
    "TYPING": "T",
    "CALIBRATION": "Q",
    "ERROR": "",
}
ARM_JOINT_SHORT = ("B", "S", "E", "WB", "WT")
ARM_JOINTS = (
    ("Base", "arm_base_position"),
    ("Shldr", "shoulder_position"),
    ("Elbow", "elbow_position"),
    ("WstBnd", "wrist_bend_position"),
    ("WstTst", "wrist_twist_position"),
    ("Gripper", "gripper_position"),
)
# Joints whose feedback the arm needs before it can move.  The gripper is
# Teensy-side and may be absent without making the arm unready.
ARM_MOTOR_KEYS = tuple(key for _, key in ARM_JOINTS[:5])

# Options that toggle a rover mode.  They latch locally on the key edge so
# the chip stays green after release; telemetry changes still resync it.
ARM_TOGGLES = (
    ("PLANAR", "toggle_planar"),
    ("POSLOCK", "toggle_position_lock"),
    ("ORILOCK", "toggle_orientation_lock"),
)

# The rover clears the code after the next successful command, so this is
# only a backstop for a dropped clear packet. One window for every code.
ARM_ERROR_HOLD_SECONDS = 5.0

# A joint counts as moving when its angle changed at least once in this
# window.  It is intentionally short so the readout drops back promptly.
ARM_MOVING_WINDOW_SECONDS = 0.25

# Characters before the "|" divider in the two-column option rows.  The
# lock rows set the visual width; every group uses the same value so the
# dividers line up.
OPTION_COLUMN_WIDTH = 16

# Arm encoder telemetry travels as centi-degrees in an INT_16.
ARM_ANGLE_KEYS = {
    "arm_base_position",
    "shoulder_position",
    "elbow_position",
    "wrist_bend_position",
    "wrist_twist_position",
    "gripper_position",
}


def text_table(headers, rows, indent="  ", min_width=4,
               compact_first=False) -> list[str]:
    """Bordered text table in the SpaceMouse readout style.

    ``headers`` is the header row and ``rows`` are (label, *values).
    Labels are left-aligned; headers and values are right-aligned in
    columns at least ``min_width`` characters wide.  ``compact_first``
    removes the padding around the first column so short row labels such
    as the pose table's A/T/R sit tight against the border.
    """
    label_width = max(
        min_width, len(str(headers[0])),
        *(len(str(row[0])) for row in rows))
    data_width = max(
        min_width,
        *(len(str(cell)) for row in rows for cell in row[1:]),
        *(len(str(header)) for header in headers[1:]),
    )

    def line(cells) -> str:
        values = [f"{str(cell):>{data_width}}" for cell in cells[1:]]
        if compact_first:
            return f"{indent}|{cells[0]}|" + " | ".join(values) + " |"
        body = " | ".join(
            [f"{str(cells[0]):<{label_width}}"] + values)
        return f"{indent}| {body} |"

    rendered = [line(headers)]
    rendered.extend(line(row) for row in rows)
    return rendered


# Telemetry signals from the rover's arm_pose packet (centi-units).
_POSE_SIGNALS = ("pose_x", "pose_y", "pose_z",
                 "pose_roll", "pose_pitch", "pose_yaw")


def _pose_table(x, y, z, roll, pitch, yaw):
    """Formatted pose table; position [in] and rotation [deg]."""
    return text_table(("A", "X", "Y", "Z"), [
        ("T", f"{float(x):.1f}", f"{float(y):.1f}", f"{float(z):.1f}"),
        ("R", f"{float(roll):.1f}", f"{float(pitch):.1f}",
         f"{float(yaw):.1f}"),
    ], indent="", min_width=1, compact_first=True)


def arm_pose_lines(telemetry: dict) -> list[str]:
    """End-effector pose table from the rover's arm_pose telemetry.

    The rover owns the pose calculation, so the basestation never derives
    it from joint angles.  Until the first pose packet arrives the table
    shows placeholders.
    """
    try:
        values = [float(telemetry[key]) / 100.0 for key in _POSE_SIGNALS]
    except (KeyError, TypeError, ValueError):
        return text_table(("A", "X", "Y", "Z"), [
            ("T", "---", "---", "---"),
            ("R", "---", "---", "---"),
        ], indent="", min_width=1, compact_first=True)
    return _pose_table(*values)


def arm_ready(telemetry: dict) -> bool:
    """True when joint feedback is available to draw.

    Enable state and E-STOP are shown as panel notes instead of hiding the
    table: the operator still needs the angles and pose while the outputs
    are inhibited.  A missing motor key means there is nothing to draw (for
    example an arm Teensy disconnect).
    """
    return all(telemetry.get(key) is not None for key in ARM_MOTOR_KEYS)


def arm_not_ready_reason(telemetry: dict) -> str:
    """Human-readable reason the Arm panel has no data to show."""
    if not isinstance(telemetry.get("_received_at"), (int, float)):
        return "Waiting for arm telemetry"
    if any(telemetry.get(key) is None for key in ARM_MOTOR_KEYS):
        return "Waiting for joint feedback"
    return "Arm not ready"


def teleop_active(snap) -> bool:
    """True when a SpaceMouse or jog axis exceeds the teleop deadzone."""
    spacemouse = (snap or {}).get("spacemouse") or {}
    try:
        return any(
            abs(float(spacemouse.get(axis, 0))) > 8
            for axis in ("x", "y", "z", "rx", "ry", "rz"))
    except (TypeError, ValueError):
        return False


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


def configure_tags(widget):
    """Configure the Text tags used by the Arm module panel."""
    widget.tag_configure("header", foreground="#1c71d8")
    widget.tag_configure("label", foreground="#444444")
    widget.tag_configure("mode", foreground="#6a1b9a", background="#f3e8ff")
    widget.tag_configure(
        "mode_pnp", foreground="#1c71d8", background="#e8f2ff")
    widget.tag_configure(
        "mode_pnpf", foreground="#6a1b9a", background="#f3e8ff")
    widget.tag_configure(
        "mode_planar", foreground="#0b6b3a", background="#e6ffe9")
    widget.tag_configure(
        "mode_home", foreground="#a16207", background="#fff4d6")
    widget.tag_configure(
        "mode_zenith", foreground="#0f766e", background="#ccfbf1")
    widget.tag_configure(
        "option_on", foreground="#000000", background="#b7f7c1")
    widget.tag_configure(
        "option_off", foreground="#000000", background="#ffc7c7")
    widget.tag_configure("off", foreground="#888888")
    widget.tag_configure("lock", foreground="#c2410c")
    widget.tag_configure("home", foreground="#a16207")
    widget.tag_configure("error", foreground="#ffffff", background="#b91c1c")
    widget.tag_configure("table_header", foreground="#1c71d8")
    widget.tag_configure("angle", foreground="#333333")
    widget.tag_configure(
        "row_free", foreground="#0b6b3a", background="#e6ffe9")
    widget.tag_configure(
        "row_locked", foreground="#b91c1c", background="#fde8e8")
    widget.tag_configure(
        "row_moving", foreground="#a16207", background="#fff4d6")
    widget.tag_configure("group", foreground="#1c71d8", underline=True)
    widget.tag_configure(
        "telemetry_live", foreground="#ffffff", background="#1a7f37",
        font=("TkDefaultFont", 11, "bold"))
    widget.tag_configure(
        "telemetry_missing", foreground="#ffffff", background="#b91c1c",
        font=("TkDefaultFont", 11, "bold"))


class ArmPanel:
    """Renders Arm telemetry into a Text widget and tracks rejections."""

    def __init__(self, widget):
        self.widget = widget
        configure_tags(widget)
        # Last arm rejection shown.  The rover only increments
        # arm_error_seq on a new error, so a repeat of the same code is
        # not mistaken for a fresh one.
        self._error_seq = 0
        self._error_text = ""
        self._error_at = 0.0
        self._last_state = None
        # Per-joint angle cache for the "moving" readout.
        self._last_angles = {}
        self._moved_at = {}
        # Local latch for mode toggles (Planar / locks).  They must stay
        # green after the key is released, not just while it is held.
        self._toggle_state = {}
        self._toggle_seen = {}
        self._arm_keys_prev = {}

    def reset(self):
        """Forget cached telemetry so the next packet redraws from scratch."""
        self._last_state = None
        self._error_seq = 0
        self._error_text = ""
        self._error_at = 0.0
        self._last_angles.clear()
        self._moved_at.clear()
        self._toggle_state.clear()
        self._toggle_seen.clear()
        self._arm_keys_prev.clear()

    def draw(self, telemetry, snap=None):
        """Colored arm state + joint table in the Arm module panel."""
        snap = snap or {}
        if not arm_ready(telemetry):
            self._draw_not_ready(telemetry)
            return
        mode = int(telemetry.get("arm_operation_mode", 0))
        flags = int(telemetry.get("arm_flags", 0))
        locked = int(telemetry.get("locked_joints", 0))
        angles = tuple(telemetry.get(key) for _, key in ARM_JOINTS)
        moving = self._moving_joints(telemetry, time.monotonic())
        motor_keys = ARM_MOTOR_KEYS
        angles_live = all(telemetry.get(key) is not None
                          for key in motor_keys)
        arm_keys = snap.get("arm_keyboard") or {}
        guide_active = bool(arm_keys.get("guide_orientation"))
        rest_active = bool(arm_keys.get("rest"))
        solenoid_active = bool(arm_keys.get("solenoid_strike"))
        teleop = teleop_active(snap)

        flag_bit = {name.upper(): bit for bit, name in ARM_FLAG_NAMES}

        def flag_on(name):
            return bool(flags & (1 << flag_bit[name]))

        def changing(action):
            return bool(arm_keys.get(action))

        toggles = {
            flag: self._toggle_on(flag, action, flag_on(flag), arm_keys)
            for flag, action in ARM_TOGGLES
        }
        self._arm_keys_prev = dict(arm_keys)

        error_code = int(telemetry.get("arm_error_code", 0) or 0)
        error_arg = int(telemetry.get("arm_error_arg", 0) or 0)
        error_seq = int(telemetry.get("arm_error_seq", 0) or 0)
        if error_seq != self._error_seq:
            self._error_seq = error_seq
            # Prefer the original rejection reason; retain numeric mapping
            # for older rovers that do not send arm_error_message.
            error_message = str(
                telemetry.get("arm_error_message") or "").strip()
            self._error_text = (
                error_message or error_text(error_code, error_arg))
            self._error_at = time.time()
            log.debug("Arm error banner: code=%s arg=%s seq=%s text=%r",
                      error_code, error_arg, error_seq, self._error_text)
        error_age = (time.time() - self._error_at
                     if self._error_at else None)
        show_error = (bool(self._error_text) and error_age is not None
                      and error_age < ARM_ERROR_HOLD_SECONDS)

        received = telemetry.get("_received_at")
        age_bucket = (int(max(0.0, time.time() - received))
                      if isinstance(received, (int, float)) else None)
        pose = tuple(telemetry.get(key) for key in _POSE_SIGNALS)
        key_state = tuple(
            sorted((key, bool(value)) for key, value in arm_keys.items()))
        toggle_state = tuple(toggles[flag] for flag, _ in ARM_TOGGLES)
        state_key = (mode, flags, locked, angles, moving, pose,
                     age_bucket, teleop, key_state, toggle_state,
                     bool(telemetry.get("rover_estop")),
                     bool(telemetry.get("arm_enabled")),
                     self._error_seq,
                     int(error_age) if error_age is not None else None)
        if self._last_state == state_key:
            return
        self._last_state = state_key

        widget = self.widget
        top = widget.index("@0,0")
        stick = widget.yview()[1] >= 0.999
        widget.config(state="normal")
        widget.delete("1.0", "end")
        if telemetry.get("rover_estop"):
            widget.insert(
                "end", "E-STOP active: arm outputs inhibited\n", ("error",))
        elif not telemetry.get("arm_enabled"):
            widget.insert(
                "end", "Arm disabled: outputs inhibited\n", ("off",))
        if not angles_live:
            # No motor angles: show the angle + RPY readouts and the error,
            # with every setting/option hidden.
            self._insert_joint_table(
                widget, telemetry, locked, moving, show_state=False)
            self._insert_error(widget, show_error, error_age)
            self._insert_footer(widget, telemetry, angles_live)
            self._insert_pose(widget, telemetry)
            self._restore_view(widget, top, stick)
            return

        self._insert_joint_table(widget, telemetry, locked, moving)
        self._insert_error(widget, show_error, error_age)
        widget.insert("end", "\n")

        # Target locks sit next to the limit types they constrain.  Joint
        # drive is no longer exposed: the arm stays on position controls.
        groups = (
            ("Limits & Locks", (
                (ARM_OPTION_KEYS["FLIPPED"], "Flipped", flag_on("FLIPPED")),
                (ARM_OPTION_KEYS["PLANAR"], "Planar", toggles["PLANAR"]),
                (ARM_OPTION_KEYS["POSLOCK"], "Pos Lock",
                 toggles["POSLOCK"]),
                (ARM_OPTION_KEYS["ORILOCK"], "Ori Lock",
                 toggles["ORILOCK"]),
            )),
            ("Actions", (
                (ARM_OPTION_KEYS["FLIP"], "Flipping",
                 flag_on("FLIP") or changing("flip")),
                (ARM_OPTION_KEYS["HOME"], "Home All",
                 flag_on("HOME") or changing("home")),
                (ARM_OPTION_KEYS["GUIDE"], "Guide", guide_active),
                (ARM_OPTION_KEYS["REST"], "Rest", rest_active),
                (ARM_OPTION_KEYS["ZENITH"], "Zenith",
                 flag_on("ZENITH") or changing("zenith")),
                (ARM_OPTION_KEYS["SOL"], "Solenoid", solenoid_active),
                (ARM_OPTION_KEYS["COBOT"], "Cobot", flag_on("COBOT")),
                (ARM_OPTION_KEYS["TYPING"], "Typing", flag_on("TYPING")),
                (ARM_OPTION_KEYS["CALIBRATION"], "Calib.",
                 flag_on("CALIBRATION")),
            )),
        )
        for title, rows in groups:
            self._insert_options(widget, title, rows)

        widget.insert("end", "Lock: 1-5   Lock All: L\n", ("off",))
        widget.insert("end", "Home: Shift+1-5\n", ("off",))
        self._insert_footer(widget, telemetry, angles_live)
        self._insert_pose(widget, telemetry)
        self._restore_view(widget, top, stick)

    def _draw_not_ready(self, telemetry):
        """Replace stale arm data with a clear not-ready readout."""
        reason = arm_not_ready_reason(telemetry)
        received = telemetry.get("_received_at")
        age_bucket = (int(max(0.0, time.time() - received))
                      if isinstance(received, (int, float)) else None)
        state_key = ("not_ready", reason, age_bucket)
        if self._last_state == state_key:
            return
        # Drop local latches and angle caches so reconnecting starts clean.
        self.reset()
        self._last_state = state_key

        widget = self.widget
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", "ARM NOT READY\n", ("telemetry_missing",))
        widget.insert("end", reason + "\n", ("off",))
        widget.insert("end", "\n", ("off",))
        widget.insert("end", last_packet_line(telemetry) + "\n", ("header",))
        widget.config(state="disabled")

    @staticmethod
    def _insert_options(widget, title, rows):
        """Two colored key/label chips per line, e.g. ``[P] Planar``.

        The whole chip is black text on a green background when the option
        is on (or in progress) and on a red background when it is off.  The
        divider column is shared by every group so the pipes line up.
        """
        widget.insert("end", f"{title}\n", ("group",))
        for start in range(0, len(rows), 2):
            pair = rows[start:start + 2]
            for column, (key, label, on) in enumerate(pair):
                chip = f"[{key}] {label}" if key else f"  {label}"
                # Pad inside the tag so the color fills the whole column.
                cell = chip.ljust(OPTION_COLUMN_WIDTH)
                widget.insert(
                    "end", cell,
                    ("option_on" if on else "option_off",))
                if column == 0 and len(pair) == 2:
                    widget.insert("end", "| ", ("off",))
            widget.insert("end", "\n", ("off",))
        widget.insert("end", "\n", ("off",))

    def _toggle_on(self, flag, action, on_now, arm_keys):
        """Latch a mode toggle on its key edge and resync from telemetry.

        ``on_now`` is the rover flag.  A fresh flag change wins; otherwise
        a newly pressed key flips the local state, which keeps the chip
        green after release until the rover reports the new flag.
        """
        state = self._toggle_state.get(action)
        seen = self._toggle_seen.get(action)
        if state is None or seen is None:
            state = on_now
        elif on_now != seen:
            state = on_now
        if arm_keys.get(action) and not self._arm_keys_prev.get(action):
            state = not state
        self._toggle_state[action] = state
        self._toggle_seen[action] = on_now
        return state

    def _moving_joints(self, telemetry, now):
        """Return per-joint flags for movement in the last 0.25 seconds."""
        moving = []
        for _, key in ARM_JOINTS:
            value = telemetry.get(key)
            if value is None:
                self._last_angles.pop(key, None)
                self._moved_at.pop(key, None)
                moving.append(False)
                continue
            try:
                value = float(value)
            except (TypeError, ValueError):
                self._last_angles.pop(key, None)
                self._moved_at.pop(key, None)
                moving.append(False)
                continue
            previous = self._last_angles.get(key)
            if previous is not None and value != previous:
                self._moved_at[key] = now
            self._last_angles[key] = value
            changed_at = self._moved_at.get(key)
            moving.append(
                changed_at is not None
                and now - changed_at <= ARM_MOVING_WINDOW_SECONDS)
        return tuple(moving)

    @staticmethod
    def _restore_view(widget, top, stick):
        """Keep the previous scroll position after a content rewrite."""
        widget.config(state="disabled")
        if stick:
            widget.yview_moveto(1.0)
        else:
            widget.yview(top)

    @staticmethod
    def _insert_footer(widget, telemetry, angles_live):
        """Put link status and packet age below the controls."""
        widget.insert("end", "\n", ("off",))
        widget.insert(
            "end",
            "ARM TELEMETRY: LIVE" if angles_live
            else "ARM TELEMETRY: MISSING",
            ("telemetry_live" if angles_live else "telemetry_missing",))
        widget.insert("end", "\n", ("off",))
        widget.insert(
            "end", last_packet_line(telemetry) + "\n", ("header",))

    @staticmethod
    def _insert_pose(widget, telemetry):
        """Insert the end-effector XYZ + RPY table at the very bottom."""
        widget.insert("end", "\nEND EFFECTOR POSE\n", ("table_header",))
        for line in arm_pose_lines(telemetry):
            widget.insert("end", line + "\n", ("off",))

    def _insert_error(self, widget, show_error, error_age):
        """Insert the last command rejection as a one-line ERROR row."""
        widget.insert("end", "\nERROR: ", ("table_header",))
        if show_error:
            widget.insert(
                "end", f"{self._error_text}  ({error_age:.0f}s)",
                ("error",))
        else:
            widget.insert("end", "-----", ("off",))
        widget.insert("end", "\n", ("off",))

    @staticmethod
    def _insert_joint_table(widget, telemetry, locked, moving,
                            show_state=True):
        """Insert the joint angle table, optionally with lock/moving state."""
        if show_state:
            widget.insert(
                "end",
                f"{'#':>2} {'JOINT':<7}{'ANGLE':>6} {'LOCK':>4} "
                f"{'MOVE':>4}\n",
                ("table_header",))
        else:
            widget.insert(
                "end", f"{'#':>2} {'JOINT':<7}{'ANGLE':>6}\n",
                ("table_header",))
        for index, (name, key) in enumerate(ARM_JOINTS):
            value = telemetry.get(key)
            try:
                angle = f"{float(value) / 100.0:6.1f}"
            except (TypeError, ValueError):
                angle = f"{'--':>6}"
            if not show_state:
                widget.insert(
                    "end", f"{index + 1:>2} {name:<7}{angle}", ("off",))
                widget.insert("end", "\n", ("off",))
                continue
            is_locked = index < 5 and bool(locked & (1 << index))
            is_moving = bool(moving[index])
            if is_locked:
                tag = "row_locked"
            elif is_moving:
                tag = "row_moving"
            else:
                tag = "row_free"
            lock_text = "[x]" if is_locked else "[ ]"
            moving_text = "[x]" if is_moving else "[ ]"
            widget.insert(
                "end",
                f"{index + 1:>2} {name:<7}{angle} {lock_text:>4} "
                f"{moving_text:>4}",
                (tag,))
            widget.insert("end", "\n", ("off",))


def last_packet_line(telemetry):
    """Arm panel footer: timestamp plus integer age."""
    received_at = telemetry.get("_received_at")
    if not isinstance(received_at, (int, float)):
        return "Last: --:--:--   |  --s ago"
    age = max(0.0, time.time() - received_at)
    stamp = time.strftime("%H:%M:%S", time.localtime(received_at))
    return f"Last: {stamp}   |  {int(age):02d}s ago"
