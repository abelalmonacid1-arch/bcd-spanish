#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The small copy of a screenshot that goes with Send Log: BCDScreenshotShrink.swift is compiled with its rules and run on real pictures.

  check-bcd-screenshot.py [--require-swift]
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


# ---- the small copy -------------------------------------------------------------------------------------------------

swiftc = shutil.which("swiftc")
if not swiftc:
    check(not args.require_swift, "swiftc on the host (the small copy's behaviour)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-shrink-") as t:
        exe = Path(t) / "run"
        b = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(exe), str(APP / "BCDSessionCore.swift"),
                            str(APP / "BCDScreenshotShrink.swift"), str(R / "tests/host/bcd_shot_shrink_checks.swift")], capture_output=True, text=True)
        check(b.returncode == 0, "the small copy's code and its checks compile on the host (BCDScreenshotShrink.swift alone with the rules)", b.stderr[-1500:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            oks = [l for l in r.stdout.splitlines() if l.startswith("ok")]
            bad = [l for l in r.stdout.splitlines() if l.startswith("FAIL") or l.startswith("     ")]
            check(r.returncode == 0 and len(oks) >= 20, f"the small copy: {len(oks)} checks (steps, the search, real pictures: size, shape, no metadata, the floor)", "\n      ".join(bad[:12]))

print("check-bcd-screenshot: " + ("PASS" if failures == 0 else f"{failures} FAILED"))
sys.exit(0 if failures == 0 else 1)
