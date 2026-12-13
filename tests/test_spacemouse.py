# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : test_spacemouse.py
# purpose       : HID report parsing and hidraw fallback helpers
# created on    : 11/29/2026
# ------------------------------------------------------------------
"""SpaceMouse reader tests that do not need the physical device."""

import struct

from basestation.devices import spacemouse
from basestation.devices.spacemouse import SpaceMouse


def test_single_report_carries_all_six_axes():
    """SpaceMouse Wireless BT sends report 1 with 12 bytes of axes."""
    sm = SpaceMouse()
    report = bytes([0x01]) + struct.pack("<hhhhhh", 10, -20, 30, -40, 50, -60)
    for _ in range(spacemouse._FILTER_LENGTH):
        sm._process_report(report)
    assert sm.get_state() == {
        "x": 10, "y": 20, "z": -30, "rx": -40, "ry": -50, "rz": 60,
        "buttons": 0,
    }


def test_axis_signs_are_applied_before_filtering():
    # The basestation owns the single set of sign changes: every translation
    # except x and every rotation except rx is flipped.
    assert spacemouse._AXIS_SIGNS == {
        "x": 1, "y": -1, "z": -1, "rx": 1, "ry": -1, "rz": -1,
    }


def test_split_translation_and_rotation_reports():
    sm = SpaceMouse()
    trans = bytes([0x01]) + struct.pack("<hhh", 1, 2, 3)
    rot = bytes([0x02]) + struct.pack("<hhh", -4, -5, -6)
    for _ in range(spacemouse._FILTER_LENGTH):
        sm._process_report(trans)
        sm._process_report(rot)
    assert sm.get_state() == {
        "x": 1, "y": -2, "z": -3, "rx": -4, "ry": 5, "rz": 6, "buttons": 0,
    }


def test_buttons_report():
    sm = SpaceMouse()
    sm._process_report(bytes([0x03]) + struct.pack("<H", 0b11))
    assert sm.get_state()["buttons"] == 0b11


def test_spacepilot_buttons_report_is_24_bit():
    """The SpacePilot sends report 03 B1 B2 B3, not a uint16."""
    sm = SpaceMouse()
    sm._process_report(bytes([0x03, 0x00, 0x10, 0x00]))  # Shift
    assert sm.get_state()["buttons"] == 0x001000
    sm._process_report(bytes([0x03, 0x01, 0x00, 0x01]))  # bits 0 and 20
    assert sm.get_state()["buttons"] == 0x010001


def test_hidraw_candidates_parse_sysfs_uevent(tmp_path, monkeypatch):
    entries = {
        "hidraw0": "HID_ID=0003:000080EE:00000021\nHID_NAME=VirtualBox USB Tablet\n",
        "hidraw1": ("HID_ID=0003:0000256F:0000C63A\n"
                    "HID_NAME=3Dconnexion SpaceMouse Wireless BT\n"),
    }
    for name, uevent in entries.items():
        device = tmp_path / name / "device"
        device.mkdir(parents=True)
        (device / "uevent").write_text(uevent)
    monkeypatch.setattr(spacemouse, "_HIDRAW_SYSFS", str(tmp_path))

    candidates = SpaceMouse._hidraw_candidates()
    assert [c["path"] for c in candidates] == [
        "/dev/hidraw0", "/dev/hidraw1"]
    assert candidates[1] == {
        "vendor_id": 0x256F,
        "product_id": 0xC63A,
        "product_string": "3Dconnexion SpaceMouse Wireless BT",
        "path": "/dev/hidraw1",
    }


def test_hidraw_node_is_accepted_as_a_spacemouse():
    sm = SpaceMouse()
    info = SpaceMouse._hidraw_candidates()
    if not any(i["vendor_id"] == 0x256F for i in info):
        return  # no device on this machine; detection is covered above
    assert sm._looks_like_spacemouse(
        next(i for i in info if i["vendor_id"] == 0x256F))


def _record_openers(monkeypatch, sm, hidraw_first):
    calls = []

    def opener(name, result):
        def call():
            calls.append(name)
            return result
        return call

    monkeypatch.setattr(spacemouse, "_HIDRAW_FIRST", hidraw_first)
    monkeypatch.setattr(sm, "_open_hidraw", opener("hidraw", (None, None)))
    monkeypatch.setattr(sm, "_open_hidapi", opener("hidapi", (None, None)))
    monkeypatch.setattr(sm, "_warn_open_failure", lambda: None)
    return calls


def test_linux_tries_hidraw_before_hidapi(monkeypatch):
    sm = SpaceMouse()
    calls = _record_openers(monkeypatch, sm, hidraw_first=True)
    assert not sm._open()
    assert calls == ["hidraw", "hidapi"]


def test_non_linux_tries_hidapi_before_hidraw(monkeypatch):
    sm = SpaceMouse()
    calls = _record_openers(monkeypatch, sm, hidraw_first=False)
    assert not sm._open()
    assert calls == ["hidapi", "hidraw"]
