#!/bin/bash
# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : setup_spacemouse_lcd.sh
# purpose       : install lib3dxdisp and the SpacePilot udev rule
# usage         : ./tools/setup_spacemouse_lcd.sh [--skip-apt]
# created on    : 11/25/2026
# ------------------------------------------------------------------
# The upstream 3dxdisp Makefile only builds a static lib3dxdisp.a; the
# basestation loads a shared object with ctypes, so build that directly.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC_DIR="$REPO_ROOT/build/3dxdisp"
REPO_URL="https://github.com/jtsiomb/3dxdisp.git"
PREFIX="/usr/local"
SKIP_APT=0

for arg in "$@"; do
    case "$arg" in
        --skip-apt) SKIP_APT=1 ;;
        -h|--help)
            echo "usage: $0 [--skip-apt]"
            echo
            echo "Builds lib3dxdisp.so into $PREFIX/lib and writes"
            echo "/etc/udev/rules.d/3dxdisp.rules for USB 046d:c625."
            echo "Needs sudo for apt, udev, and the install prefix."
            exit 0 ;;
        *) echo "unknown argument: $arg" >&2; exit 2 ;;
    esac
done

if [ "$(id -u)" -eq 0 ]; then
    SUDO=""
else
    SUDO="sudo"
fi

step() { echo "==> $*"; }

if [ "$SKIP_APT" -eq 0 ]; then
    step "Installing build dependencies"
    $SUDO apt-get update
    $SUDO apt-get install -y git build-essential libudev-dev
fi

step "Installing udev rules"
printf '%s\n' \
    'KERNEL=="hidraw[0-9]*", ATTRS{idVendor}=="046d", ATTRS{idProduct}=="c625", MODE="0666"' \
    | $SUDO tee /etc/udev/rules.d/3dxdisp.rules >/dev/null
# The same reader is used for every 3Dconnexion model, so install the
# repository's general rule as well.  Without it a SpaceMouse Wireless
# opens as root-only hidraw and the axes stay zero.
$SUDO install -m 644 "$REPO_ROOT/tools/spacemouse.rules" \
    /etc/udev/rules.d/99-spacemouse.rules
$SUDO udevadm control --reload-rules
$SUDO udevadm trigger --subsystem-match=hidraw --subsystem-match=usb

if [ ! -d "$SRC_DIR/.git" ]; then
    step "Cloning 3dxdisp into $SRC_DIR"
    mkdir -p "$(dirname "$SRC_DIR")"
    git clone --depth 1 "$REPO_URL" "$SRC_DIR"
fi

step "Building and installing lib3dxdisp.so"
(cd "$SRC_DIR" && cc -O2 -fPIC -shared -Wall -Isrc \
    src/3dxdisp.c src/hidapi/hid.c -ludev -o lib3dxdisp.so)
$SUDO install -d "$PREFIX/lib" "$PREFIX/include"
$SUDO install -m 755 "$SRC_DIR/lib3dxdisp.so" "$PREFIX/lib/lib3dxdisp.so"
$SUDO install -m 644 "$SRC_DIR/src/3dxdisp.h" "$PREFIX/include/3dxdisp.h"
$SUDO ldconfig

PYTHON="$REPO_ROOT/.venv/bin/python3"
[ -x "$PYTHON" ] || PYTHON="$(command -v python3)"
step "Verifying the library loads"
"$PYTHON" - <<'PY'
import ctypes
import ctypes.util

name = ctypes.util.find_library("3dxdisp")
print("find_library:", name or "not found")
if not name:
    raise SystemExit("lib3dxdisp is not on the loader path - check ldconfig")
ctypes.CDLL(name)
print("ctypes load: OK")
PY

if ! "$PYTHON" -c "import PIL" 2>/dev/null; then
    echo "note: Pillow missing - run ./auto_boot/setup.sh or pip install Pillow"
fi

if command -v lsusb >/dev/null 2>&1 && ! lsusb | grep -qi '046d:c625'; then
    echo "note: no SpacePilot (046d:c625) detected."
    echo "      The LCD only exists on the SpacePilot; a SpaceMouse Wireless"
    echo "      BT or SpaceNavigator has no display, so the basestation will"
    echo "      log that the LCD is unavailable and keep running normally." >&2
fi

echo
echo "done - test the display with:"
echo "  $PYTHON tools/spacemouse_lcd.py --probe"
echo "  $PYTHON tools/spacemouse_lcd.py --text 'hello rover'"
echo
echo "the live status screen starts automatically with:"
echo "  $PYTHON -m basestation"
