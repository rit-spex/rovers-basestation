# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : test_spacemouse_lcd.py
# purpose       : frame encoding and ctypes call checks for the
#                 SpacePilot LCD driver
# created on    : 11/25/2026
# ------------------------------------------------------------------
"""SpacePilot LCD tests. They skip when Pillow is not installed."""

import pytest

pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from basestation.devices import spacemouse_lcd  # noqa: E402
from basestation.devices.spacemouse_lcd import (FRAME_BYTES, LCD_HEIGHT,  # noqa: E402
                                        LCD_REFRESH_HZ, LCD_WIDTH,
                                        LCDStatusLoop, SpacePilotLCD,
                                        encode_frame, render_splash,
                                        render_status)


def blank_image():
    return Image.new("1", (LCD_WIDTH, LCD_HEIGHT), 0)


def test_frame_is_one_byte_per_pixel():
    image = blank_image()
    image.putpixel((3, 0), 1)
    image.putpixel((LCD_WIDTH - 1, LCD_HEIGHT - 1), 1)
    data = encode_frame(image)
    assert len(data) == FRAME_BYTES == 15360
    assert data[3] == 1
    assert data[-1] == 1
    assert sum(data) == 2


def test_frames_must_be_native_size():
    with pytest.raises(ValueError, match="240x64"):
        encode_frame(Image.new("1", (100, 100), 0))


def test_render_status_produces_a_non_blank_native_frame():
    snapshot = {
        "mode": "arm",
        "simulation": True,
        "drive_speed": 100,
        "reverse": True,
        "states": {"xbox": {"AXIS_LY": 150, "AXIS_RY": 50}},
        "spacemouse": {"x": 12, "y": -40, "z": 0,
                       "rx": 1, "ry": 2, "rz": 3, "buttons": 5},
        "arm_keyboard": {"guide_orientation": True},
        "telemetry": {
            "arm_operation_mode": 1,
            "arm_flags": 0b00100101,  # Home, Flipped, PosLock
            "locked_joints": 0b01010,
            "homing_joints": 0b00100,
            "arm_base_position": 1230,
            "shoulder_position": -4500,
            "elbow_position": 6790,
            "wrist_bend_position": 1200,
            "wrist_twist_position": -800,
            "gripper_position": 2500,
            "_received_at": 1000.0,
        },
    }
    image = render_status(snapshot, wall_time=1000.5)
    assert image.size == (LCD_WIDTH, LCD_HEIGHT)
    assert image.mode == "1"
    assert image.getbbox() is not None


def test_render_status_handles_a_disconnected_spacemouse():
    image = render_status({"spacemouse": None, "mode": "nothing"},
                          wall_time=0)
    assert image.size == (LCD_WIDTH, LCD_HEIGHT)
    assert image.getbbox() is not None


def test_splash_is_non_blank():
    assert render_splash().getbbox() is not None


def test_splash_has_a_subtitle_line_below_the_title():
    image = render_splash()
    assert image.tobytes() != render_splash(subtitle="").tobytes()
    top = image.crop((0, 0, LCD_WIDTH, LCD_HEIGHT // 2))
    bottom = image.crop((0, LCD_HEIGHT // 2, LCD_WIDTH, LCD_HEIGHT))
    assert top.getbbox() is not None
    assert bottom.getbbox() is not None


def test_lcd_status_loop_defaults_to_3_hz():
    assert LCD_REFRESH_HZ == 3.0
    loop = LCDStatusLoop(lcd=object())
    assert loop._period == pytest.approx(1.0 / 3.0)


def test_render_status_shows_splash_when_estopped():
    snapshot = {
        "mode": "arm",
        "telemetry": {"_received_at": 100.0, "rover_estop": True},
    }
    assert (render_status(snapshot, wall_time=100.5).tobytes()
            == render_splash().tobytes())


def test_render_status_shows_splash_for_stale_telemetry():
    snapshot = {
        "mode": "nothing",
        "telemetry": {"_received_at": 100.0, "rover_estop": False},
    }
    assert (render_status(snapshot, wall_time=103.0).tobytes()
            == render_splash().tobytes())


def test_render_status_shows_splash_before_the_first_packet():
    assert (render_status({"mode": "nothing"}, wall_time=10.0).tobytes()
            == render_splash().tobytes())


def test_live_running_rover_does_not_use_the_splash():
    snapshot = {
        "mode": "nothing",
        "telemetry": {"_received_at": 100.0, "rover_estop": False},
    }
    assert (render_status(snapshot, wall_time=100.5).tobytes()
            != render_splash().tobytes())


class FakeLibrary:
    """Records the calls the driver makes into lib3dxdisp."""

    def __init__(self):
        self.calls = []

    def tdx_open(self):
        self.calls.append(("open",))
        return 0

    def tdx_clear(self, value):
        self.calls.append(("clear", value))

    def tdx_update(self):
        self.calls.append(("update",))

    def tdx_blit(self, x, y, width, height, pixels):
        self.calls.append(("blit", x, y, width, height, bytes(pixels)))

    def tdx_close(self):
        self.calls.append(("close",))


def driver_with_fake_library():
    lcd = SpacePilotLCD(library="/nonexistent/lib3dxdisp.so",
                        device_present=lambda: True)
    fake = FakeLibrary()
    lcd._lib = fake
    return lcd, fake


def test_displayless_spacemouse_skips_the_lcd_driver(caplog):
    """A SpaceMouse Wireless BT must not call the SpacePilot-only driver."""
    lcd = SpacePilotLCD(library="/nonexistent/lib3dxdisp.so",
                        device_present=lambda: False)
    fake = FakeLibrary()
    lcd._lib = fake
    with caplog.at_level("INFO", logger=spacemouse_lcd.__name__):
        assert not lcd.show(blank_image())
        assert not lcd.show(blank_image())
    assert ("open",) not in fake.calls
    assert sum("No SpacePilot LCD" in rec.message
               for rec in caplog.records) == 1


def test_spacepilot_detection_reads_hidraw_sysfs(tmp_path, monkeypatch):
    device = tmp_path / "hidraw3" / "device"
    device.mkdir(parents=True)
    (device / "uevent").write_text(
        "HID_ID=0003:0000046D:0000C625\nHID_NAME=3Dconnexion SpacePilot\n")
    monkeypatch.setattr(spacemouse_lcd, "_HIDRAW_SYSFS", str(tmp_path))
    monkeypatch.setattr(spacemouse_lcd, "_USB_SYSFS",
                        str(tmp_path / "no-usb"))
    assert spacemouse_lcd.spacepilot_connected()


def test_spacepilot_detection_falls_back_to_usb_sysfs(tmp_path, monkeypatch):
    """Some kernels expose the device on USB without a hidraw uevent."""
    usb = tmp_path / "usb"
    device = usb / "1-1"
    device.mkdir(parents=True)
    (device / "idVendor").write_text("046d\n")
    (device / "idProduct").write_text("c625\n")
    monkeypatch.setattr(spacemouse_lcd, "_HIDRAW_SYSFS",
                        str(tmp_path / "no-hidraw"))
    monkeypatch.setattr(spacemouse_lcd, "_USB_SYSFS", str(usb))
    assert spacemouse_lcd.spacepilot_connected()


def test_spacepilot_detection_ignores_other_devices(tmp_path, monkeypatch):
    for name, uevent in {
        "hidraw0": "HID_ID=0003:000080EE:00000021\n",
        "hidraw1": ("HID_ID=0003:0000256F:0000C63A\n"
                    "HID_NAME=3Dconnexion SpaceMouse Wireless BT\n"),
    }.items():
        device = tmp_path / "hidraw" / name / "device"
        device.mkdir(parents=True)
        (device / "uevent").write_text(uevent)
    usb = tmp_path / "usb" / "1-2"
    usb.mkdir(parents=True)
    (usb / "idVendor").write_text("256f\n")
    (usb / "idProduct").write_text("c63a\n")
    monkeypatch.setattr(spacemouse_lcd, "_HIDRAW_SYSFS",
                        str(tmp_path / "hidraw"))
    monkeypatch.setattr(spacemouse_lcd, "_USB_SYSFS", str(tmp_path / "usb"))
    assert not spacemouse_lcd.spacepilot_connected()


def test_show_opens_blits_and_updates():
    lcd, fake = driver_with_fake_library()
    assert lcd.show(blank_image())
    blit = next(call for call in fake.calls if call[0] == "blit")
    assert blit[1:5] == (0, 0, LCD_WIDTH, LCD_HEIGHT)
    assert len(blit[5]) == FRAME_BYTES
    assert fake.calls.index(("update",)) < fake.calls.index(blit)
    assert fake.calls[-1] == ("update",)


def test_driver_never_reopens_after_close():
    """3dxdisp leaves a freed HID pointer, so tdx_open must not run again."""
    lcd, fake = driver_with_fake_library()
    assert lcd.show(blank_image())
    lcd.close()
    assert not lcd.ensure_open()
    assert fake.calls.count(("open",)) == 1
