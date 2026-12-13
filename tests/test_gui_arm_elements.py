"""Arm panel rendering helpers (no Tk widget required)."""

import time

from basestation.panels.arm import (ArmRenderer, OPTION_COLUMN_WIDTH,
                                    arm_pose_lines, teleop_active)
from basestation.panels.base import text_table
from basestation.panels.inputs import arm_keyboard_lines


class FakeText:
    """The parts of a tkinter Text widget that ArmRenderer touches."""

    def __init__(self):
        self.parts = []
        self.runs = []
        self.tags = {}

    def configure(self, **_kwargs):
        pass

    def tag_configure(self, name, **kwargs):
        self.tags[name] = kwargs

    def config(self, **_kwargs):
        pass

    def yview(self):
        return (0.0, 1.0)

    def yview_moveto(self, _value):
        pass

    def yview_scroll(self, _units, _what):
        pass

    def index(self, _index):
        return "1.0"

    def see(self, _index):
        pass

    def update_idletasks(self):
        pass

    def delete(self, *_args):
        self.parts.clear()
        self.runs.clear()

    def insert(self, _index, text, _tags=()):
        self.parts.append(text)
        if isinstance(_tags, str):
            _tags = (_tags,)
        self.runs.append((text, tuple(_tags)))

    def text(self):
        return "".join(self.parts)


def chip_tag(widget, chip):
    """Tags on the padded cell that contains ``chip``."""
    return next(
        (tags for text, tags in widget.runs if text.strip() == chip), ())


def live_telemetry(**extra):
    telemetry = {
        "arm_enabled": True,
        "rover_estop": False,
        "arm_base_position": 0,
        "shoulder_position": 0,
        "elbow_position": 0,
        "wrist_bend_position": 0,
        "wrist_twist_position": 0,
        "_received_at": time.time(),
    }
    telemetry.update(extra)
    return telemetry


def test_text_table_columns_line_up():
    lines = text_table(("Axis", "X", "Y"),
                       [("Trans", 1, 22), ("Rot", -3, 0)])
    assert len(set(map(len, lines))) == 1  # every row is padded alike
    assert "Axis" in lines[0] and "Trans" in lines[1] and "22" in lines[1]


def test_pose_table_waits_for_rover_telemetry():
    lines = arm_pose_lines({})
    assert len(lines) == 3
    assert "--" in lines[1] and "--" in lines[2]


def test_pose_table_uses_rover_telemetry():
    telemetry = {
        "pose_x": 1234, "pose_y": -500, "pose_z": 650,
        "pose_roll": 100, "pose_pitch": -200, "pose_yaw": 9000,
    }
    lines = arm_pose_lines(telemetry)
    assert "12.3" in lines[1] and "-5.0" in lines[1] and "6.5" in lines[1]
    assert "1.0" in lines[2] and "-2.0" in lines[2] and "90.0" in lines[2]


def test_teleop_deadzone():
    assert teleop_active({"spacemouse": {"x": 9}})
    assert not teleop_active({"spacemouse": {"x": 8}})
    assert not teleop_active({})


def test_pose_angle_tables_are_compact():
    lines = arm_pose_lines({
        "pose_x": 1234, "pose_y": -500, "pose_z": 650,
        "pose_roll": 100, "pose_pitch": -200, "pose_yaw": 9000,
    })
    assert lines[0].startswith("|A|")
    assert lines[1].startswith("|T|")
    assert lines[2].startswith("|R|")
    assert "| A |" not in lines[0]
    assert len(set(map(len, lines))) == 1


def test_arm_keyboard_legend_only_lists_keys_in_use():
    lines = arm_keyboard_lines({"flip": True, "home": False})
    assert lines == ["Keyboard:", "    [F]"]


def test_arm_keyboard_legend_hides_action_descriptions():
    lines = arm_keyboard_lines({
        "joint_drive": False, "toggle_planar": False,
        "toggle_position_lock": True, "toggle_orientation_lock": False,
        "guide_orientation": True, "lock_all_joints": False,
    })
    assert lines[0] == "Keyboard:"
    assert "[I]" in lines[1] and "[G]" in lines[1]
    assert "[J]" not in lines[1] and "[P]" not in lines[1]
    for description in ("Flip", "Home", "Pos Lock", "Ori Lock", "Guide"):
        assert description not in "\n".join(lines)


def test_arm_keyboard_legend_is_empty_when_no_keys_are_held():
    assert arm_keyboard_lines({"flip": False}) == ["Keyboard:", "    (none)"]


def _joint_line(text, number):
    return next(
        line for line in text.splitlines() if line.startswith(f"{number:>2} "))


def test_arm_panel_stays_visible_when_arm_is_disabled():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(arm_enabled=False), {})

    text = widget.text()
    assert "ARM NOT READY" not in text
    assert "Arm disabled: outputs inhibited" in text
    assert "Limits & Locks" in text
    assert "END EFFECTOR POSE" in text


def test_arm_panel_stays_visible_while_estopped():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(rover_estop=True), {})

    text = widget.text()
    assert "ARM NOT READY" not in text
    assert "E-STOP active: arm outputs inhibited" in text
    assert "Base" in text


def test_arm_panel_keeps_structure_with_dashes_when_feedback_is_missing():
    widget = FakeText()
    panel = ArmRenderer(widget)
    telemetry = live_telemetry()
    telemetry.pop("elbow_position")
    panel.draw(telemetry, {})

    text = widget.text()
    assert "ARM NOT READY" not in text
    assert "3 Elbow      --" in text
    assert "Limits & Locks" in text
    assert "Actions" in text
    assert "ARM TELEMETRY: MISSING" in text
    assert "END EFFECTOR POSE" in text
    assert "|T|--- | --- | --- |" in text


def test_arm_panel_redraws_after_enable_state_changes():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(arm_enabled=False), {})
    assert "Arm disabled: outputs inhibited" in widget.text()

    panel.draw(live_telemetry(), {})
    text = widget.text()
    assert "Arm disabled" not in text
    assert "Limits & Locks" in text


def test_arm_panel_reads_out_rest_action():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(
        live_telemetry(locked_joints=0b11111),
        {"arm_keyboard": {"rest": True}})
    text = widget.text()
    assert "L     Lock All" not in text
    assert "[R] Rest" in text
    assert chip_tag(widget, "[R] Rest") == ("option_on",)
    assert "Lock All: L" in text and "Home: Shift+1-5" in text
    assert "Rest: R" not in text


def test_arm_panel_groups_follow_requested_order():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(), {})
    text = widget.text()
    assert "KEY   OPTION" not in text
    assert "ERROR: -----" in text
    positions = [text.index(title) for title in
                 ("Limits & Locks", "Actions")]
    assert positions == sorted(positions)
    assert "Target Locks" not in text and "Limit Types" not in text
    # Joint drive is gone; position is the only drive mode and is implicit.
    assert "Drive Modes" not in text
    assert "Joint" not in text
    assert "Position" not in text


def test_arm_panel_shows_typing_calibration_and_cobot_modes():
    widget = FakeText()
    panel = ArmRenderer(widget)

    panel.draw(live_telemetry(), {})
    assert chip_tag(widget, "[C] Cobot") == ("option_off",)
    assert chip_tag(widget, "[T] Typing") == ("option_off",)
    assert chip_tag(widget, "[Q] Calib.") == ("option_off",)
    text = widget.text()
    assert "Modes" not in text
    assert text.index("Actions") < text.index("[C] Cobot")

    # The rover carries these as control-source flag bits, not key presses,
    # so the chips stay lit while the mode owns the arm.
    panel.draw(live_telemetry(arm_flags=1 << 9), {})
    assert chip_tag(widget, "[C] Cobot") == ("option_on",)
    assert chip_tag(widget, "[T] Typing") == ("option_off",)
    assert chip_tag(widget, "[Q] Calib.") == ("option_off",)

    panel.draw(live_telemetry(arm_flags=1 << 10), {})
    assert chip_tag(widget, "[T] Typing") == ("option_on",)
    assert chip_tag(widget, "[C] Cobot") == ("option_off",)

    panel.draw(live_telemetry(arm_flags=1 << 11), {})
    assert chip_tag(widget, "[Q] Calib.") == ("option_on",)
    assert chip_tag(widget, "[T] Typing") == ("option_off",)


def test_arm_panel_reads_out_zenith_as_an_action():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(arm_flags=1 << 7), {})
    text = widget.text()
    assert text.index("Actions") < text.index("[Z] Zenith")
    assert chip_tag(widget, "[Z] Zenith") == ("option_on",)


def test_arm_panel_numbers_joint_rows():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(
        arm_base_position=1234, gripper_position=2500), {})
    text = widget.text()
    assert "# JOINT" in text
    assert "MOVE" in text and "MOVING" not in text
    assert _joint_line(text, 1).startswith(" 1 Base")
    assert _joint_line(text, 6).startswith(" 6 Gripper")


def test_arm_panel_moving_column_tracks_recent_changes(monkeypatch):
    clock = {"now": 100.0}
    monkeypatch.setattr(
        "basestation.panels.arm.time.monotonic",
        lambda: clock["now"])
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(arm_base_position=0), {})
    assert _joint_line(widget.text(), 1).endswith("[ ]")

    clock["now"] += 0.05
    panel.draw(live_telemetry(arm_base_position=100), {})
    assert _joint_line(widget.text(), 1).endswith("[x]")

    # After the 0.25 s window the same angle reads as stopped.
    clock["now"] += 0.30
    panel.draw(live_telemetry(arm_base_position=100), {})
    assert _joint_line(widget.text(), 1).endswith("[ ]")


def test_arm_panel_draws_two_colored_options_per_line():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(), {})
    text = widget.text()
    lines = text.splitlines()
    limit_row = lines[lines.index("Limits & Locks") + 1]
    assert "[F] Flipped" in limit_row and "[P] Planar" in limit_row
    assert "|" in limit_row
    lock_row = lines[lines.index("Limits & Locks") + 2]
    assert "[I] Pos Lock" in lock_row and "[O] Ori Lock" in lock_row
    assert "[ON ]" not in text and "[OFF]" not in text
    # Off options use a red background with black text.
    assert chip_tag(widget, "[F] Flipped") == ("option_off",)
    assert chip_tag(widget, "[Z] Zenith") == ("option_off",)
    assert widget.tags["option_on"]["foreground"] == "#000000"
    assert widget.tags["option_off"]["foreground"] == "#000000"
    assert widget.tags["option_on"]["background"] != \
        widget.tags["option_off"]["background"]


def test_action_key_turns_green_while_changing():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(), {"arm_keyboard": {"zenith": True}})
    assert chip_tag(widget, "[Z] Zenith") == ("option_on",)


def test_option_dividers_line_up_across_groups():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(), {})
    columns = {
        line.index("|")
        for line in widget.text().splitlines()
        if line.startswith("[") and "|" in line
    }
    assert columns == {OPTION_COLUMN_WIDTH}


def test_option_background_fills_the_column():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(), {})
    cells = [
        text for text, tags in widget.runs
        if tags in (("option_on",), ("option_off",))
    ]
    assert cells
    assert all(len(cell) == OPTION_COLUMN_WIDTH for cell in cells)


def test_target_lock_and_solenoid_keys():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(), {})
    text = widget.text()
    assert "[I] Pos Lock" in text
    assert "[O] Ori Lock" in text
    assert "[S] Solenoid" in text


def test_toggle_chip_stays_green_after_release():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(), {})
    assert chip_tag(widget, "[P] Planar") == ("option_off",)

    panel.draw(live_telemetry(), {"arm_keyboard": {"toggle_planar": True}})
    assert chip_tag(widget, "[P] Planar") == ("option_on",)

    # Releasing the key must not clear a toggle.
    panel.draw(live_telemetry(), {"arm_keyboard": {"toggle_planar": False}})
    assert chip_tag(widget, "[P] Planar") == ("option_on",)

    panel.draw(live_telemetry(), {"arm_keyboard": {"toggle_planar": True}})
    assert chip_tag(widget, "[P] Planar") == ("option_off",)


def test_toggle_syncs_from_telemetry():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(arm_flags=1 << 3), {})
    assert chip_tag(widget, "[P] Planar") == ("option_on",)
    panel.draw(live_telemetry(arm_flags=0), {})
    assert chip_tag(widget, "[P] Planar") == ("option_off",)


def test_joint_rows_stay_aligned_on_the_gripper_line():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(gripper_position=2500), {})
    rows = [line for line in widget.text().splitlines()
            if line[:2].strip().isdigit()]
    assert len(rows) == 6
    assert len({line.index("[") for line in rows}) == 1


def test_arm_panel_drops_status_line_and_puts_pose_last():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(arm_flags=1 << 7), {})
    text = widget.text()
    assert "STATUS" not in text
    # The end-effector pose block is the last thing in the panel.
    assert text.rindex("END EFFECTOR POSE") > text.rindex("ARM TELEMETRY")
    assert text.rstrip().splitlines()[-1].startswith("|R|")


def test_error_banner_prefers_actual_rejection_reason():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(
        arm_error_code=23,
        arm_error_seq=1,
        arm_error_message="Resting blocked: shoulder or elbow is locked"), {})

    assert "Resting blocked: shoulder or elbow is locked" in widget.text()
    assert "Arm command rejected" not in widget.text()


def test_error_banner_shows_text_then_expires():
    widget = FakeText()
    panel = ArmRenderer(widget)
    panel.draw(live_telemetry(arm_error_code=1, arm_error_arg=5,
                              arm_error_seq=1), {})
    assert "Octant 5 requires Planar" in widget.text()

    # Same sequence number: the banner is not re-stamped, so it ages out.
    panel._error_at -= 10
    panel.draw(live_telemetry(arm_error_code=1, arm_error_arg=5,
                              arm_error_seq=1, arm_flags=1), {})
    assert "Octant 5 requires Planar" not in widget.text()
    assert "--" in widget.text()  # the ERROR row is still there
