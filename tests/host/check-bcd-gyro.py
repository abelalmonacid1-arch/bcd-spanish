#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Gyro aim (round 603): turning the phone aims the game, as the mouse or as the controller's right stick.

Per game, off until its player turns it on (the game page's Gyro aim, the in-game menu's Controls › Gyro aim), with a
sensitivity, a dead zone, inversion, a choice of which vertical the turning is measured around, and "only while this
controller button is held". CoreMotion's device motion drives it; the mouse gets whole relative counts through the
controller right-stick mouse's own exit (HardwareInput.postRelative), the stick is merged into player 1 in GamepadInput.

  check-bcd-gyro.py [--require-swift]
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


harness = (R / "tests/host/bcd_gyro_checks.swift").read_text()


# ---- behaviour -------------------------------------------------------------------------------------------
SWIFTC = shutil.which("swiftc")
if not SWIFTC:
    check(not args.require_swift, "swiftc for the behaviour checks", "not found")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-gyro-") as tmp:
        main = Path(tmp) / "main.swift"
        main.write_text(harness)
        exe = Path(tmp) / "check"
        r = subprocess.run([SWIFTC, "-O", str(APP / "BCDGyroAim.swift"), str(main), "-o", str(exe)], capture_output=True, text=True)
        check(r.returncode == 0, "the gyro's behaviour checks compile on the host", r.stderr or r.stdout)
        if r.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL") or line.startswith("ALL"):
                    print("  " + line)
            check(r.returncode == 0, "the gyro aims as described", r.stdout + r.stderr)

if failures:
    print(f"{failures} FAILED")
    sys.exit(1)
print("PASS: gyro aim")
