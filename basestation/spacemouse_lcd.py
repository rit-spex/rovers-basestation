# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : spacemouse_lcd.py
# purpose       : draw frames on the 3Dconnexion SpacePilot LCD through
#                 the lib3dxdisp C library
# created on    : 11/25/2026
# last modified : 11/25/2026
# ------------------------------------------------------------------
"""SpacePilot LCD driver.

The SpacePilot's 240x64 monochrome LCD is driven with HID feature reports
by the `3dxdisp` C library (https://github.com/jtsiomb/3dxdisp).
tools/setup_spacemouse_lcd.sh builds lib3dxdisp.so and installs the udev
rule.

Everything here is optional: without the library, Pillow, or the device,
the basestation logs it and keeps running.
"""

import ctypes
import ctypes.util
import logging
import os
import threading
import time

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # Pillow is only needed to render frames
    Image = ImageDraw = ImageFont = None

log = logging.getLogger(__name__)

LCD_WIDTH = 240
LCD_HEIGHT = 64
FRAME_BYTES = LCD_WIDTH * LCD_HEIGHT  # tdx_blit takes one byte per pixel
DEFAULT_LIBRARY = "/usr/local/lib/lib3dxdisp.so"
SPLASH_TEXT = "RIT SPEX ROVERS"
SPLASH_SUBTITLE = "Basestation"
# Status text is readable at 3 Hz without saturating the LCD's HID path.
LCD_REFRESH_HZ = 3.0
LCD_REFRESH_PERIOD = 1.0 / LCD_REFRESH_HZ
# Keep in sync with gui.TELEMETRY_TIMEOUT.
TELEMETRY_TIMEOUT_SECONDS = 2.5

# Only the SpacePilot has the 240x64 LCD.  SpaceMouse Wireless, SpaceMouse
# Pro, SpaceNavigator, and friends are displayless; lib3dxdisp prints a
# scary "tdx_open: failed to open space pilot hid device" line if it is
# asked to open one, so check the USB id first.
SPACEPILOT_IDS = frozenset({(0x046D, 0xC625)})
_HIDRAW_SYSFS = "/sys/class/hidraw"
_USB_SYSFS = "/sys/bus/usb/devices"


def find_library(explicit: str | None = None) -> str | None:
    """Locate lib3dxdisp, preferring an explicit path or /usr/local."""
    for path in (explicit, DEFAULT_LIBRARY):
        if path and os.path.exists(path):
            return path
    return ctypes.util.find_library("3dxdisp")


def _read_hex(path):
    try:
        with open(path) as fh:
            return int(fh.read().strip(), 16)
    except (OSError, ValueError):
        return None


def detected_hid_ids() -> set[tuple[int, int]]:
    """Every (vendor, product) id visible through hidraw or USB sysfs."""
    ids = set()
    try:
        names = os.listdir(_HIDRAW_SYSFS)
    except OSError:
        names = []
    for name in names:
        if not name.startswith("hidraw"):
            continue
        uevent = os.path.join(_HIDRAW_SYSFS, name, "device", "uevent")
        try:
            with open(uevent) as fh:
                fields = dict(
                    line.split("=", 1) for line in fh.read().splitlines()
                    if "=" in line)
        except OSError:
            continue
        parts = fields.get("HID_ID", "").split(":")
        if len(parts) != 3:
            continue
        try:
            ids.add((int(parts[1], 16), int(parts[2], 16)))
        except ValueError:
            continue
    try:
        entries = os.listdir(_USB_SYSFS)
    except OSError:
        entries = []
    for entry in entries:
        base = os.path.join(_USB_SYSFS, entry)
        vendor = _read_hex(os.path.join(base, "idVendor"))
        product = _read_hex(os.path.join(base, "idProduct"))
        if vendor is not None and product is not None:
            ids.add((vendor, product))
    return ids


def spacepilot_connected() -> bool:
    """True when a SpacePilot (the model with the LCD) is attached.

    Some kernels expose the device on the USB bus but do not give us a
    readable hidraw uevent, so both sources are consulted.
    """
    return bool(detected_hid_ids() & SPACEPILOT_IDS)


def _require_pillow():
    if Image is None:
        raise RuntimeError(
            "Pillow is not installed (pip install Pillow) - "
            "the SpacePilot LCD needs it to render frames")


def _check_image(image):
    """Convert to 1-bit if needed and enforce the native canvas size."""
    _require_pillow()
    if not isinstance(image, Image.Image):
        raise TypeError("expected a PIL.Image.Image")
    if image.mode != "1":
        # convert("1") dithers; threshold instead so text stays crisp.
        image = image.convert("L").point(
            lambda value: 255 if value >= 128 else 0, mode="1")
    if image.size != (LCD_WIDTH, LCD_HEIGHT):
        raise ValueError(
            f"LCD frames must be {LCD_WIDTH}x{LCD_HEIGHT}, "
            f"got {image.size[0]}x{image.size[1]}")
    return image


def encode_frame(image) -> bytes:
    """PIL image -> 15360 bytes, one 0/1 byte per pixel for tdx_blit.

    tdx_blit_packed would end up in the same internal framebuffer with the
    same HID traffic, so the packed path buys nothing.
    """
    raw = _check_image(image).tobytes()
    return bytes((value >> bit) & 1
                 for value in raw for bit in range(7, -1, -1))


def load_font(size: int, bold: bool = False):
    """DejaVu Sans Mono when present, else Pillow's built-in font."""
    _require_pillow()
    names = ("DejaVuSansMono-Bold.ttf",) if bold else ()
    names += ("DejaVuSansMono.ttf",)
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)  # Pillow >= 10.1
    except TypeError:
        return ImageFont.load_default()


def render_lines(lines, font_size: int = 11):
    """Render short lines of text onto a 240x64 1-bit canvas."""
    image = Image.new("1", (LCD_WIDTH, LCD_HEIGHT), 0)
    draw = ImageDraw.Draw(image)
    font = load_font(font_size)
    y = 2
    for line in lines:
        draw.text((2, y), str(line), font=font, fill=1)
        y += font_size + 2
        if y >= LCD_HEIGHT:
            break
    return image


def render_splash(text: str = SPLASH_TEXT,
                  subtitle: str = SPLASH_SUBTITLE):
    """Centered title used while the rover is offline or E-stopped."""
    _require_pillow()
    image = Image.new("1", (LCD_WIDTH, LCD_HEIGHT), 0)
    draw = ImageDraw.Draw(image)

    lines = []
    for line, font in ((text, load_font(16, bold=True)),
                       (subtitle, load_font(11))):
        left, top, right, bottom = draw.textbbox((0, 0), line, font=font)
        lines.append((line, font, left, top, right - left, bottom - top))

    gap = 2
    y = (LCD_HEIGHT - (sum(line[5] for line in lines) + gap)) // 2
    for line, font, left, top, width, height in lines:
        x = (LCD_WIDTH - width) // 2 - left
        draw.text((x, y - top), line, font=font, fill=1)
        y += height + gap
    return image


def _telemetry_offline(telemetry: dict, wall_time: float) -> bool:
    """True until telemetry arrives and again once it goes stale."""
    received = telemetry.get("_received_at")
    if not isinstance(received, (int, float)):
        return True
    return wall_time - received >= TELEMETRY_TIMEOUT_SECONDS


_ARM_MODES = {0: "PNP", 1: "PNPF", 2: "PLAN", 3: "HOME", 4: "ZEN"}
_ARM_JOINTS = (
    ("BASE", "arm_base_position"),
    ("SHLDR", "shoulder_position"),
    ("ELBOW", "elbow_position"),
    ("WBEND", "wrist_bend_position"),
    ("WTWST", "wrist_twist_position"),
    ("GRIP", "gripper_position"),
)
_ARM_FLAGS = {"HOME": 0, "FLIP": 1, "FLIPPED": 2, "PLANAR": 3,
              "JOINT": 4, "POSLOCK": 5, "ORILOCK": 6, "ZENITH": 7}
_LOCK_ICON = (
    "..###..",
    "..#.#..",
    ".#####.",
    "#######",
    "#######",
    "#######",
    "#######",
)
_HOME_ICON = (
    "...#...",
    "..###..",
    ".#####.",
    "#######",
    "##...##",
    "##...##",
    "#######",
)


def _flag(flags: int, name: str) -> bool:
    return bool(flags & (1 << _ARM_FLAGS[name]))


def _draw_icon(draw, x: int, y: int, rows):
    for dy, row in enumerate(rows):
        for dx, bit in enumerate(row):
            if bit == "#":
                draw.point((x + dx, y + dy), fill=1)


def _draw_check(draw, x: int, y: int, on: bool):
    if on:
        draw.rectangle((x, y, x + 4, y + 4), fill=1)
    else:
        draw.rectangle((x, y, x + 4, y + 4), outline=1)


def _age(telemetry: dict, wall_time: float) -> str:
    received = telemetry.get("_received_at")
    if not isinstance(received, (int, float)):
        return "WAIT"
    return f"{max(0, int(wall_time - received))}s"


def render_arm(snapshot: dict, wall_time: float | None = None):
    """Split arm view: SpaceMouse | angles/lock/home | modes | state."""
    _require_pillow()
    wall_time = time.time() if wall_time is None else wall_time
    telemetry = snapshot.get("telemetry") or {}
    flags = int(telemetry.get("arm_flags", 0) or 0)
    operation_mode = int(telemetry.get("arm_operation_mode", 0) or 0)
    locked = int(telemetry.get("locked_joints", 0) or 0)
    homing = int(telemetry.get("homing_joints", 0) or 0)
    arm_keys = snapshot.get("arm_keyboard") or {}

    spacemouse = snapshot.get("spacemouse")
    if spacemouse is None:
        sm_rows = ["OFFLINE"]
    else:
        sm_rows = [
            f"{label:<2}{spacemouse.get(axis, 0):>5}"
            for label, axis in (("X", "x"), ("Y", "y"), ("Z", "z"),
                                ("RX", "rx"), ("RY", "ry"), ("RZ", "rz"))
        ]

    link = "UDP" if snapshot.get("simulation") else "XBEE"
    mode_rows = (
        ("F FLIP", _flag(flags, "FLIPPED")),
        ("P PLAN", _flag(flags, "PLANAR")),
        ("Z ZEN", _flag(flags, "ZENITH")),
        ("I POS", not _flag(flags, "JOINT")),
        ("J JNT", _flag(flags, "JOINT")),
    )
    state_rows = (
        ("POSLK", _flag(flags, "POSLOCK")),
        ("ORILK", _flag(flags, "ORILOCK")),
        ("GUIDE", bool(arm_keys.get("guide_orientation"))),
        ("SOL", bool(arm_keys.get("solenoid_strike"))),
        ("HOME", _flag(flags, "HOME")),
    )

    image = Image.new("1", (LCD_WIDTH, LCD_HEIGHT), 0)
    draw = ImageDraw.Draw(image)
    font = load_font(8)
    font_sm = load_font(9)
    for x in (47, 130, 184):
        draw.line((x, 0, x, LCD_HEIGHT - 1), fill=1)

    # SpaceMouse axes.  Font 9 keeps "Z" legible; at 8 it reads as "I".
    for index, row in enumerate(sm_rows):
        draw.text((2, 4 + index * 10), row, font=font_sm, fill=1)

    # Joint angles with the lock/home symbols right after the number.
    draw.text((50, 0), "ARM DEG", font=font, fill=1)
    draw.text((110, 0), "L", font=font, fill=1)
    draw.text((119, 0), "H", font=font, fill=1)
    for index, (label, key) in enumerate(_ARM_JOINTS):
        y = 9 + index * 9
        try:
            angle = f"{float(telemetry[key]) / 100.0:>6.1f}"
        except (KeyError, TypeError, ValueError):
            angle = f"{'--':>6}"
        draw.text((50, y), f"{label:<5} {angle}", font=font, fill=1)
        if index < 5 and locked & (1 << index):
            _draw_icon(draw, 110, y + 1, _LOCK_ICON)
        if index < 5 and homing & (1 << index):
            _draw_icon(draw, 119, y + 1, _HOME_ICON)

    # Limit/drive buttons plus the link age.
    draw.text((134, 0), "MODES", font=font, fill=1)
    for index, (label, on) in enumerate(mode_rows):
        y = 9 + index * 9
        _draw_check(draw, 134, y + 1, on)
        draw.text((141, y), label, font=font, fill=1)
    draw.text((134, 54), f"{link} {_age(telemetry, wall_time)}",
              font=font, fill=1)

    # Operation mode, target locks, and momentary actions.
    draw.text((188, 0), "STATE", font=font, fill=1)
    draw.text((188, 9), _ARM_MODES.get(operation_mode, "?"),
              font=font, fill=1)
    for index, (label, on) in enumerate(state_rows):
        y = 18 + index * 9
        _draw_check(draw, 188, y + 1, on)
        draw.text((195, y), label, font=font, fill=1)
    return image


def render_general(snapshot: dict, wall_time: float | None = None):
    """Link, mode, drive, SpaceMouse, and Xbox status screen."""
    _require_pillow()
    wall_time = time.time() if wall_time is None else wall_time
    telemetry = snapshot.get("telemetry") or {}
    received = telemetry.get("_received_at")
    rover = (f"LIVE {max(0.0, wall_time - received):.1f}s"
             if isinstance(received, (int, float)) else "WAIT")
    spacemouse = snapshot.get("spacemouse")
    xbox = (snapshot.get("states") or {}).get("xbox", {})
    reverse = "REV" if snapshot.get("reverse") else "FWD"
    mode = str(snapshot.get("mode", "none")).upper()
    speed = int(snapshot.get("drive_speed", 0))
    if spacemouse is None:
        sm_lines = ["SM  NOT CONNECTED"]
    else:
        sm_lines = [
            f"SM   X{spacemouse.get('x', 0):>5}"
            f" Y{spacemouse.get('y', 0):>5} Z{spacemouse.get('z', 0):>5}",
            f"SM  RX{spacemouse.get('rx', 0):>5}"
            f" RY{spacemouse.get('ry', 0):>5}"
            f" RZ{spacemouse.get('rz', 0):>5}",
        ]

    return render_lines([
        f"LINK {'UDP SIM' if snapshot.get('simulation') else 'XBEE'}"
        f"   ROVER {rover}",
        f"MODE {mode:<7} {speed:3d}% {reverse}",
        *sm_lines,
        f"XBOX LY{xbox.get('AXIS_LY', 0):>4}"
        f" RY{xbox.get('AXIS_RY', 0):>4}"
        f" BTN {(spacemouse or {}).get('buttons', 0):04x}",
    ], font_size=9)


def render_status(snapshot: dict, wall_time: float | None = None):
    """Splash while offline/E-stopped, else the Arm or general status view."""
    wall_time = time.time() if wall_time is None else wall_time
    telemetry = snapshot.get("telemetry") or {}
    estop = bool(
        snapshot.get("rover_estop", telemetry.get("rover_estop", False)))
    if estop or _telemetry_offline(telemetry, wall_time):
        return render_splash()
    if snapshot.get("mode") == "arm":
        return render_arm(snapshot, wall_time)
    return render_general(snapshot, wall_time)


class SpacePilotLCD:
    """Thread-safe ctypes wrapper around lib3dxdisp.

    The device is opened once and closed at shutdown.  tdx_close() frees
    the HID handle without clearing it, so a second tdx_open() would
    double-free, and this wrapper refuses to reopen after close.
    """

    def __init__(self, library: str | None = None,
                 device_present=None):
        self._lock = threading.Lock()
        self._lib = None
        self._library_path = library
        self._device_present = device_present or spacepilot_connected
        self._absent_logged = False
        self._open = False
        self._disabled = False

    @property
    def library_path(self):
        return self._library_path

    def load(self) -> bool:
        """Load the shared library and declare the function signatures."""
        if self._lib is not None:
            return True
        path = find_library(self._library_path)
        if path is None:
            log.warning("lib3dxdisp not found - run "
                        "tools/setup_spacemouse_lcd.sh")
            return False
        try:
            lib = ctypes.CDLL(path)
        except OSError:
            log.warning("could not load %s", path, exc_info=True)
            return False

        lib.tdx_open.restype = ctypes.c_int
        lib.tdx_open.argtypes = []
        lib.tdx_close.restype = None
        lib.tdx_close.argtypes = []
        lib.tdx_clear.restype = None
        lib.tdx_clear.argtypes = [ctypes.c_ubyte]
        lib.tdx_update.restype = None
        lib.tdx_update.argtypes = []
        lib.tdx_blit.restype = None
        lib.tdx_blit.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.POINTER(ctypes.c_ubyte)]

        self._lib = lib
        self._library_path = path
        return True

    def ensure_open(self) -> bool:
        with self._lock:
            if self._open:
                return True
            if self._disabled:
                return False
            # Do this before loading the library: a plain SpaceMouse has no
            # LCD, so neither a missing library nor a udev rule matters.
            if not self._device_present():
                if not self._absent_logged:
                    log.info("No SpacePilot LCD detected (USB 046d:c625); "
                             "the LCD stays off")
                    self._absent_logged = True
                return False
            if not self.load():
                self._disabled = True
                return False
            if self._lib.tdx_open() != 0:
                log.warning("SpacePilot LCD found but tdx_open failed "
                            "(library %s); check the udev rule and that no "
                            "other reader has claimed the USB interface",
                            self._library_path)
                self._disabled = True
                return False
            self._open = True
            log.info("SpacePilot LCD ready (%s)", self._library_path)
            # Clear whatever a previous run left on the screen.
            self._lib.tdx_clear(0)
            self._lib.tdx_update()
            return True

    def close(self):
        with self._lock:
            if self._open:
                self._lib.tdx_close()
            self._open = False
            self._disabled = True

    def show(self, image) -> bool:
        """Send one 240x64 frame.  False means the LCD is unavailable."""
        data = encode_frame(image)
        if not self.ensure_open():
            return False
        buffer = (ctypes.c_ubyte * FRAME_BYTES).from_buffer_copy(data)
        with self._lock:
            self._lib.tdx_blit(0, 0, LCD_WIDTH, LCD_HEIGHT, buffer)
            self._lib.tdx_update()
        return True


class LCDStatusLoop:
    """Redraw the LCD from the newest snapshot on its own thread.

    tdx_update is a burst of blocking HID feature reports, so it must stay
    off the 40 ms control loop.  publish() only stores the snapshot; the
    worker redraws once per period (3 Hz by default).
    """

    def __init__(self, lcd: SpacePilotLCD | None = None,
                 period: float = LCD_REFRESH_PERIOD):
        self._lcd = lcd or SpacePilotLCD()
        self._period = period
        self._lock = threading.Lock()
        self._snapshot = None
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="spacepilot-lcd")
        self._thread.start()

    def publish(self, snapshot: dict):
        with self._lock:
            self._snapshot = snapshot

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self._lcd.close()

    def _run(self):
        warned = False
        while not self._stop.wait(self._period):
            with self._lock:
                snapshot = self._snapshot
            if snapshot is None:
                continue
            try:
                self._lcd.show(render_status(snapshot))
            except Exception:
                # A render failure (e.g. Pillow missing) must not close the
                # device: the wrapper cannot reopen it safely.
                if not warned:
                    log.warning("SpacePilot LCD update failed", exc_info=True)
                    warned = True
