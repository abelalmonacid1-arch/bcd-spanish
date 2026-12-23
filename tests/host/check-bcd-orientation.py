#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The screen orientation lock for a game's session (BCDOrientation.swift, BCDOrientationLive.swift).

Opt-in: off is today's behaviour. Settings › Graphics › Screen orientation (bcd.cfg `orientation-lock`) and a game's
page (its library entry's `orientationLock`) choose "follow the device" (the default), "landscape" or a landscape with the
camera on a side; the game's own choice wins. While a library session runs and the choice is a landscape, the interface
stays in landscape whatever the device's position, and it follows the device again when the session ends.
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
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-3000:]) if detail and not cond else ""))
    ok = ok and bool(cond)


# ---------------------------------------------------------------- Swift
xcrun = shutil.which("xcrun")
if not xcrun:
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-orientation-") as t:
        t = Path(t)
        (t / "Main.swift").write_text((Path(__file__).resolve().parent / "bcd_orientation_checks.swift").read_text())
        r = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(t / "run"),
                            str(t / "Main.swift"), str(APP / "BCDOrientation.swift")], capture_output=True, text=True)
        check("the choice and the rule compile on the host", r.returncode == 0, r.stderr)
        if r.returncode == 0:
            r = subprocess.run([str(t / "run")], capture_output=True, text=True)
            print(r.stdout, end="")
            check("the choice and the rule behave", r.returncode == 0, r.stdout + r.stderr)

sys.exit(0 if ok else 1)
