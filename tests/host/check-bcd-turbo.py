#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Turbo and macros (round 604): a held button repeats, a button of the controller plays a chain of presses.

Per game, off until its player turns them on (the game page's Turbo and macros, the in-game menu's Controls › Turbo and
macros). Turbo repeats a controller button while it is held (the on-screen controller's or a paired one's) and, on the touch
controls, a mouse button or a few keys; a macro makes a button play its steps once, again and again while held, or held down
until it is pressed again. The rules are plain values (BCDTurbo.swift); BCDTurboLive.swift puts the result into the
controller's state (GamepadInput) and the touch controls' key events (BCDTouchLive).

  check-bcd-turbo.py [--require-swift]
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)[-2500:]) if detail and not cond else ""))
    if not cond:
        failures += 1


PLAIN = ["BCDTurbo.swift", "BCDKeyNames.swift", "BCDInputPrefs.swift"]
harness = (R / "tests/host/bcd_turbo_checks.swift").read_text()


# ---- behaviour -------------------------------------------------------------------------------------------
SWIFTC = shutil.which("swiftc")
if not SWIFTC:
    check(not args.require_swift, "swiftc for the behaviour checks", "not found")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-turbo-") as tmp:
        main = Path(tmp) / "main.swift"
        main.write_text(harness)
        exe = Path(tmp) / "check"
        r = subprocess.run([SWIFTC, "-O"] + [str(APP / n) for n in PLAIN] + [str(main), "-o", str(exe)], capture_output=True, text=True)
        check(r.returncode == 0, "the behaviour checks compile on the host", r.stderr or r.stdout)
        if r.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL") or line.startswith("ALL"):
                    print("  " + line)
            check(r.returncode == 0, "turbo and macros behave as described", r.stdout + r.stderr)

if failures:
    print(f"{failures} FAILED")
    sys.exit(1)
print("PASS: turbo and macros")
