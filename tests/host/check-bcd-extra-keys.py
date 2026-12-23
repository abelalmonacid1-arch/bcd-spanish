#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The extra keys (round 603): a floating key bar over the game and a second page on the bar over the iOS keyboard.

Alt+Tab, Alt+Enter, Win, F1 to F12, Esc, Del, Ins, Home, End, Page Up and Down, Space, the arrows, and Ctrl, Alt and
Shift as latches (a tap holds one for the next key, a long press locks it). Compiles
app/Madeira/BCDExtraKeys.swift with tests/host/bcd_extra_keys_checks.swift and runs it.

  check-bcd-extra-keys.py [--require-swift]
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


harness = (R / "tests/host/bcd_extra_keys_checks.swift").read_text()

# ---- behaviour -------------------------------------------------------------------------------------
SWIFTC = shutil.which("swiftc")
if not SWIFTC:
    check(not args.require_swift, "swiftc for the behaviour checks", "not found")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-extra-keys-") as tmp:
        main = Path(tmp) / "main.swift"
        main.write_text(harness)
        exe = Path(tmp) / "check"
        r = subprocess.run([SWIFTC, "-O", str(APP / "BCDExtraKeys.swift"), str(main), "-o", str(exe)], capture_output=True, text=True)
        check(r.returncode == 0, "the behaviour checks compile on the host", r.stderr or r.stdout)
        if r.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL") or line.startswith("ALL"):
                    print("  " + line)
            check(r.returncode == 0, "the extra keys press what they should", r.stdout + r.stderr)

if failures:
    print(f"{failures} FAILED")
    sys.exit(1)
print("PASS: the extra keys")
