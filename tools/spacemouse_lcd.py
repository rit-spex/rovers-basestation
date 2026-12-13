#!/usr/bin/env python3
# ------------------------------------------------------------------
#                          SPEX ROVER 2026
# ------------------------------------------------------------------
# file name     : spacemouse_lcd.py
# purpose       : write text to the SpacePilot LCD and probe the driver
# usage         : python tools/spacemouse_lcd.py --text "hello"
#                 python tools/spacemouse_lcd.py --probe
# created on    : 11/25/2026
# ------------------------------------------------------------------
"""SpacePilot LCD test tool.

Run ``--probe`` after tools/setup_spacemouse_lcd.sh to check the library,
permissions, and device in one go.  The device keeps the last frame, so
this exits immediately after writing one.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from basestation.devices.spacemouse_lcd import (LCD_HEIGHT, LCD_WIDTH,  # noqa: E402
                                        SpacePilotLCD, detected_hid_ids,
                                        find_library, render_lines,
                                        spacepilot_connected)

READY_LINES = ["SPACE PILOT", "", "LCD READY",
               f"{LCD_WIDTH}x{LCD_HEIGHT}"]

THREECONNEXION_VENDORS = (0x046D, 0x256F)


def show_probe(lcd: SpacePilotLCD) -> int:
    ids = sorted(hid for hid in detected_hid_ids()
                 if hid[0] in THREECONNEXION_VENDORS)
    print("devices : " + (", ".join(f"{v:04x}:{p:04x}" for v, p in ids)
                          or "no 3Dconnexion device"), flush=True)
    print(f"spacepilot: {'yes' if spacepilot_connected() else 'no'}",
          flush=True)
    if not spacepilot_connected():
        if ids:
            print("hint    : 3dxdisp only drives the SpacePilot "
                  "(046d:c625); this model has a different or no LCD",
                  file=sys.stderr)
        else:
            print("hint    : connect the SpacePilot (046d:c625)",
                  file=sys.stderr)
        return 1
    path = find_library(lcd.library_path)
    print(f"library : {path or 'NOT FOUND'}")
    if path is None:
        print("hint    : run tools/setup_spacemouse_lcd.sh", file=sys.stderr)
        return 1
    if not lcd.ensure_open():
        print("hint    : check the udev rule, then replug the device",
              file=sys.stderr)
        return 1
    lcd.show(render_lines(READY_LINES))
    print("status  : OK - test frame written")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Draw on the 3Dconnexion SpacePilot LCD")
    parser.add_argument("--probe", action="store_true",
                        help="check the library, permissions, and device")
    parser.add_argument("--text", action="append", metavar="LINE",
                        help="show a line of text (repeatable)")
    parser.add_argument("--font-size", type=int, default=11,
                        help="text size in pixels (default 11)")
    parser.add_argument("--library", metavar="PATH",
                        help="path to lib3dxdisp.so")
    args = parser.parse_args()

    lcd = SpacePilotLCD(args.library)
    try:
        if args.probe:
            return show_probe(lcd)
        lines = args.text or READY_LINES
        if not lcd.show(render_lines(lines, font_size=args.font_size)):
            print("error: SpacePilot LCD unavailable", file=sys.stderr)
            return 1
        return 0
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        lcd.close()


if __name__ == "__main__":
    raise SystemExit(main())
