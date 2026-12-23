#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 sky9662: touch acceleration from bcd-games #72, GPL-3.0-only, adapted by BCD on 2026-12-02.
"""Players (round 604): controller assignment, the touch controls as a player, rumble for each player.

Games see up to four XInput pads. Until now a controller took the first free slot as it connected and the touch controls were always
Player 1. Now a person can press a button on a controller to make it Player 1, 2, 3 or 4 (Settings › Controls › Controllers, the Players
card; the in-game menu's Controls › Players), say how hard each player's controller rumbles (Full, 75, 50, 25 %, Off), and have the touch
controls play as another player. What they choose is remembered by the controller's name, kind and its number among the same kind. With
nothing chosen every rule gives what it gave before.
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


harness = (R / "tests/host/bcd_players_checks.swift").read_text()
# ---- behaviour -------------------------------------------------------------------------------------------
SWIFTC = shutil.which("swiftc")
if not SWIFTC:
    check(not args.require_swift, "swiftc for the behaviour checks", "not found")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-players-") as tmp:
        main = Path(tmp) / "main.swift"
        main.write_text(harness)
        exe = Path(tmp) / "check"
        files = ["BCDKeyNames.swift", "BCDExtraKeys.swift", "BCDInputPrefs.swift", "BCDTurbo.swift", "BCDTouchLook.swift", "BCDTouchAcceleration.swift", "BCDPlayers.swift", "BCDInputActions.swift",
                 "BCDRadial.swift", "BCDAimZone.swift", "BCDGestureMap.swift", "BCDPencil.swift", "BCDInputProfile.swift"]   # the profile routes every feature
        r = subprocess.run([SWIFTC, "-O"] + [str(APP / n) for n in files] + [str(main), "-o", str(exe)], capture_output=True, text=True)
        check(r.returncode == 0, "the behaviour checks compile on the host", r.stderr or r.stdout)
        if r.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL") or line.startswith("ALL"):
                    print("  " + line)
            check(r.returncode == 0, "the players behave as described", r.stdout + r.stderr)

if failures:
    print(f"{failures} FAILED")
    sys.exit(1)
print("PASS: players")
