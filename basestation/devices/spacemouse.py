# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : spacemouse.py
# purpose       : read 6DOF motion and buttons from a 3Dconnexion
#                 SpaceMouse over HID
# created on    : 7/12/2026 - Ryan
# last modified : 7/12/2026 - Ryan
# ------------------------------------------------------------------
"""SpaceMouse HID reader.

A background thread opens the device, reads reports, and keeps the latest
state under the protocol signal names (x, y, z, rx, ry, rz, buttons).
Reconnects automatically; calls on_disconnect when the device goes away.
On Linux it prefers the kernel ``/dev/hidraw*`` node and falls back to the
installed HID binding when that node is unavailable.  Using hidraw leaves
the USB interface bound so other HID consumers (the SpacePilot LCD) can
open the same device.

Sign conventions are owned here: raw HID values are multiplied by
``_AXIS_SIGNS`` before the noise filter, so everything downstream (GUI,
LCD, and the protocol link) sees logical axes. This is the single sign
table for the whole system; rovers-ros consumes these values as-is and
must not apply a second inversion.
"""

import logging
import os
import struct
import sys
import threading
from collections import deque

from basestation.protocol import CONSTANTS

log = logging.getLogger(__name__)

# HID report ids emitted by 3Dconnexion devices
_REPORT_TRANSLATION = 0x01  # x, y, z (or full 6DOF on some models)
_REPORT_ROTATION = 0x02     # rx, ry, rz on models that split reports
_REPORT_BUTTONS = 0x03      # 16-bit or 24-bit button bitmask

_AXES = ("x", "y", "z", "rx", "ry", "rz")
# Per-axis device orientation: the single sign table for the whole system.
# The device reports every translation except x (tx) and every rotation
# except rx mirrored, so flip y, z, ry, and rz here.  Keep this as the only
# place that changes signs; rovers-ros consumes the resulting logical axes
# as-is and must not apply another inversion.
_AXIS_SIGNS = {
    "x": 1,
    "y": -1,
    "z": -1,
    "rx": 1,
    "ry": -1,
    "rz": -1,
}
_FILTER_LENGTH = 5  # ponytail: fixed noise-filter window, tune if too laggy
_RECONNECT_SECONDS = 2.0
_HIDRAW_SYSFS = "/sys/class/hidraw"
# Linux hidraw allows multiple readers; libusb claims the interface.
_HIDRAW_FIRST = sys.platform.startswith("linux")


class SpaceMouse:
    """Background HID reader for the SpaceMouse."""

    def __init__(self, on_disconnect=None):
        self._vendor_id = CONSTANTS.SPACEMOUSE.VENDOR_ID
        self._product_id = CONSTANTS.SPACEMOUSE.PRODUCT_ID
        self._on_disconnect = on_disconnect
        self._lock = threading.Lock()
        self._state = self.zero_state()
        self._connected = False
        self._stop = threading.Event()
        self._thread = None
        self._device = None
        self._seen_split_rotation = False
        self._open_warned = False
        self._history = {axis: deque(maxlen=_FILTER_LENGTH) for axis in _AXES}

    @staticmethod
    def zero_state() -> dict:
        return dict.fromkeys(_AXES, 0) | {"buttons": 0}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="spacemouse-reader")
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._on_disconnect = None  # shutting down on purpose, don't mute
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        self._close()

    def get_state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def is_connected(self) -> bool:
        with self._lock:
            return self._connected

    # ------------------------------------------------------------------
    # Background thread
    # ------------------------------------------------------------------

    def _run(self):
        while not self._stop.is_set():
            if not self._open():
                self._stop.wait(_RECONNECT_SECONDS)
                continue
            while not self._stop.is_set():
                try:
                    data = self._device.read(64)
                except Exception:
                    log.warning("SpaceMouse read error - reconnecting")
                    break
                if not data:
                    self._stop.wait(0.001)
                    continue
                self._process_report(data)
            self._close()

    def _open(self) -> bool:
        # On Linux, prefer the kernel hidraw node.  hidapi's libusb backend
        # claims the USB interface and can detach the kernel driver, which
        # makes the SpacePilot LCD library (also hidraw-based) fail even
        # though the SpaceMouse itself still reads.  hidraw allows multiple
        # readers, so the LCD and the axis reader can coexist.
        if _HIDRAW_FIRST:
            device, info = self._open_hidraw()
            if device is None:
                device, info = self._open_hidapi()
        else:
            device, info = self._open_hidapi()
            if device is None:
                device, info = self._open_hidraw()
        if device is None:
            self._warn_open_failure()
            return False
        self._open_warned = False
        self._device = device
        with self._lock:
            self._connected = True
        log.info("SpaceMouse connected (VID=0x%04X PID=0x%04X) via %s",
                 info.get("vendor_id", 0), info.get("product_id", 0),
                 info.get("path", "?"))
        return True

    def _open_hidapi(self):
        """Try every matching device through the installed HID binding."""
        try:
            import hid
        except ImportError:
            return None, None
        try:
            # Enumerate every HID interface: connection mode (cable,
            # receiver, Bluetooth) changes the product id, and the
            # configured VID/PID may name a different 3Dconnexion model.
            # Rank the configured ids and known vendors first.
            devices = sorted(
                hid.enumerate(),
                key=lambda d: (
                    d.get("product_id") != self._product_id,
                    d.get("vendor_id") not in self._KNOWN_VENDOR_IDS,
                ))
            for info in devices:
                if not self._looks_like_spacemouse(info):
                    continue
                device = self._open_device(hid, info["path"])
                if device is not None:
                    return device, info
        except Exception:
            log.debug("SpaceMouse open failed", exc_info=True)
        return None, None

    def _open_hidraw(self):
        """Open the Linux hidraw node directly.

        The ``hidapi`` wheel uses the libusb backend, which needs write
        access to ``/dev/bus/usb/...``.  Most installations only grant
        access to the ``/dev/hidraw*`` node, so fall back to reading that
        with the standard library instead of silently doing nothing.
        """
        for info in self._hidraw_candidates():
            if not self._looks_like_spacemouse(info):
                continue
            try:
                fd = os.open(info["path"], os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                log.debug("hidraw open failed for %s", info["path"],
                          exc_info=True)
                continue
            return _HidrawDevice(fd), info
        return None, None

    @staticmethod
    def _hidraw_candidates():
        """Describe Linux hidraw nodes in hidapi-style dictionaries."""
        candidates = []
        try:
            names = sorted(os.listdir(_HIDRAW_SYSFS))
        except OSError:
            return candidates
        for name in names:
            if not name.startswith("hidraw"):
                continue
            base = os.path.join(_HIDRAW_SYSFS, name)
            try:
                with open(os.path.join(base, "device", "uevent")) as fh:
                    fields = dict(
                        line.split("=", 1) for line in fh.read().splitlines()
                        if "=" in line)
            except OSError:
                continue
            parts = fields.get("HID_ID", "").split(":")
            if len(parts) != 3:
                continue
            try:
                vendor_id = int(parts[1], 16)
                product_id = int(parts[2], 16)
            except ValueError:
                continue
            candidates.append({
                "vendor_id": vendor_id,
                "product_id": product_id,
                "product_string": fields.get("HID_NAME", ""),
                "path": os.path.join("/dev", name),
            })
        return candidates

    def _warn_open_failure(self):
        """Log the reason once instead of retrying silently every 2 s."""
        if self._open_warned:
            return
        self._open_warned = True
        if self._hidraw_candidates():
            log.warning(
                "SpaceMouse found but could not be opened; check the "
                "hidraw permissions/udev rule (see tools/spacemouse.rules)")
        else:
            log.debug("no SpaceMouse detected - waiting for it to connect")

    # Vendors that ship SpaceMouse hardware: Logitech-branded units and
    # current 3Dconnexion devices (e.g. SpaceMouse Wireless 256f:c63a).
    _KNOWN_VENDOR_IDS = (0x046D, 0x256F)

    @staticmethod
    def _open_device(hid, path):
        """Open one HID path with either Python hidapi binding.

        The Linux ``hid`` package (pyhidapi) opens through the
        ``hid.Device(path=...)`` constructor and exposes non-blocking
        mode as a property.  cython-hidapi's ``hid.device()`` uses
        ``open_path()`` / ``set_nonblocking()`` instead.
        """
        try:
            if hasattr(hid, "Device") and not hasattr(hid, "device"):
                device = hid.Device(path=path)
                try:
                    device.nonblocking = True
                except AttributeError:
                    device.set_nonblocking(True)
                return device
            device = hid.device()
            device.open_path(path)
            device.set_nonblocking(True)
            return device
        except Exception:
            log.debug("HID open failed for %s", path, exc_info=True)
            return None

    def _looks_like_spacemouse(self, info: dict) -> bool:
        vendor = info.get("vendor_id")
        product = str(info.get("product_string") or "").lower()
        # The configured model (SpacePilot) and current 3Dconnexion devices
        # are unambiguous.
        if info.get("product_id") == self._product_id:
            return True
        if vendor == 0x256F:
            return True
        if "space" in product or "3dconnexion" in product:
            return True
        # 3Dconnexion hardware reports as a multi-axis controller (0x08).
        # Joystick (0x04) is also used by gamepads, so accepting it made a
        # Logitech keyboard/mouse or an Xbox pad look like a SpaceMouse.
        return info.get("usage_page") == 0x01 and info.get("usage") == 0x08

    def _close(self):
        with self._lock:
            was_connected = self._connected
            self._connected = False
            self._state = self.zero_state()
        if self._device is not None:
            try:
                self._device.close()
            except Exception:
                pass
            self._device = None
        if was_connected and self._on_disconnect is not None:
            log.info("SpaceMouse disconnected")
            self._on_disconnect()

    # ------------------------------------------------------------------
    # Report parsing
    # ------------------------------------------------------------------

    def _process_report(self, data):
        report_id, body = data[0], bytes(data[1:])
        if report_id == _REPORT_ROTATION and len(body) >= 6:
            self._seen_split_rotation = True
            self._set_axes(("rx", "ry", "rz"),
                           struct.unpack("<hhh", body[:6]))
        elif report_id == _REPORT_TRANSLATION and len(body) >= 6:
            if len(body) >= 12 and not self._seen_split_rotation:
                values = struct.unpack("<hhhhhh", body[:12])
                self._set_axes(_AXES, values)
            else:
                self._set_axes(("x", "y", "z"),
                               struct.unpack("<hhh", body[:6]))
        elif report_id == _REPORT_BUTTONS and len(body) >= 2:
            # The SpacePilot sends a 24-bit mask (report 03 B1 B2 B3);
            # older SpaceMouse models send 16 bits.
            width = 3 if len(body) >= 3 else 2
            with self._lock:
                self._state["buttons"] = int.from_bytes(
                    body[:width], "little")

    def _set_axes(self, axes, values):
        with self._lock:
            for axis, value in zip(axes, values):
                oriented = value * _AXIS_SIGNS[axis]
                self._state[axis] = self._filtered(axis, oriented)

    def _filtered(self, axis, value):
        """Return value only when the last N samples agree in sign."""
        history = self._history[axis]
        history.append(value)
        if len(history) < _FILTER_LENGTH:
            return 0
        if all(v > 0 for v in history) or all(v < 0 for v in history):
            return value
        return 0


class _HidrawDevice:
    """Minimal hidapi-style wrapper around a Linux ``/dev/hidraw*`` node."""

    def __init__(self, fd):
        self._fd = fd

    def read(self, size):
        try:
            return os.read(self._fd, size)
        except BlockingIOError:
            return b""

    def close(self):
        fd, self._fd = self._fd, -1
        if fd >= 0:
            os.close(fd)
