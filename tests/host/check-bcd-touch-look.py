#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Touch-control look (round 604): the colour of the on-screen buttons, what a press lights up in, the symbols on the face buttons.

One choice for every game (a taste of whoever holds the device), made from the in-game menu (Controls › Touch control look,
with a sample) or the game page (Touch control look): a body (Night, Graphite, Light, Outline only), a colour when pressed (BCD
violet, blue, green, red, amber, white), how a press shows (BCD light, solid, bright ring, soft) and the symbols (Xbox letters
or the PlayStation's). BCD's own look is what a player who chooses nothing has, drawn with the values and fills the controls
always had.

  check-bcd-touch-look.py [--require-swift]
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


harness = (R / "tests/host/bcd_touch_look_checks.swift").read_text()


# ---- behaviour -------------------------------------------------------------------------------------------
SWIFTC = shutil.which("swiftc")
if not SWIFTC:
    check(not args.require_swift, "swiftc for the behaviour checks", "not found")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-look-") as tmp:
        main = Path(tmp) / "main.swift"
        main.write_text(harness)
        exe = Path(tmp) / "check"
        r = subprocess.run([SWIFTC, "-O", str(APP / "BCDTouchLook.swift"), str(main), "-o", str(exe)], capture_output=True, text=True)
        check(r.returncode == 0, "the look's behaviour checks compile on the host", r.stderr or r.stdout)
        if r.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL") or line.startswith("ALL"):
                    print("  " + line)
            check(r.returncode == 0, "the look behaves as described", r.stdout + r.stderr)

if failures:
    print(f"{failures} FAILED")
    sys.exit(1)
print("PASS: touch-control look")
