#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A game that ignores Close (round 707, G1-S15: Hollow Knight DEQCHZ; 31 of 330 archive logs with a close request show no return to the library a
minute later): 45 s after the player's Close the session is still up, BCD says so and the menu's quit row becomes "End the game now", which ends the
session the way the app already ends one whose game is gone (wine_session_dock_game_quit), and nothing else.

  check-session-force-end.py [--require-swift]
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
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)) if detail and not cond else ""))
    if not cond:
        failures += 1


# ---- the rules ---------------------------------------------------------------------------------------------------------

swiftc = shutil.which("swiftc")
if not swiftc:
    check(not args.require_swift, "swiftc on the host (behaviour checks)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-forceend-") as t:
        tmp = Path(t)
        shutil.copy(R / "tests/host/session_force_end_checks.swift", tmp / "main.swift")
        exe = tmp / "run"
        b = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(exe), str(APP / "SessionForceEnd.swift"), str(tmp / "main.swift")], capture_output=True, text=True)
        check(b.returncode == 0, "the rules and their checks compile on the host", b.stderr[-2000:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
            bad = [l for l in r.stdout.splitlines() if l.startswith("FAIL") or l.startswith("     ")]
            summary = [l for l in r.stdout.splitlines() if l.startswith("session force end:")]
            check(r.returncode == 0 and summary, summary[0] if summary else "the force-end rules", "\n      ".join(bad[:10]))

print("check-session-force-end: " + ("PASS" if failures == 0 else f"{failures} FAILED"))
sys.exit(0 if failures == 0 else 1)
