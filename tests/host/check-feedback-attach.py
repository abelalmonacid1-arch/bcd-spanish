#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Settings > Feedback > "Attach my last game's log" (round 707, A2's F15: three bug reports of the round could not be matched to a session).

A bug report carries the newest game log unless the person turns that off; the choice is kept; an idea or another message carries a log only when
the person turns the switch on for it, as before. The log goes through the existing upload (LogUpload.send, scrubbed on the device) and its code goes
into the message (FeedbackUpload.send, the `log` field the intake already takes); nothing else changes.

  check-feedback-attach.py [--require-swift]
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


swiftc = shutil.which("swiftc")
if not swiftc:
    check(not args.require_swift, "swiftc on the host (behaviour checks)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-fbattach-") as t:
        tmp = Path(t)
        shutil.copy(R / "tests/host/bcd_feedback_attach_checks.swift", tmp / "main.swift")
        exe = tmp / "run"
        b = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(exe), str(APP / "BCDFeedbackAttach.swift"), str(tmp / "main.swift")],
                           capture_output=True, text=True)
        check(b.returncode == 0, "the rules and their checks compile on the host", b.stderr[-2000:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
            bad = [l for l in r.stdout.splitlines() if l.startswith("FAIL") or l.startswith("     ")]
            summary = [l for l in r.stdout.splitlines() if l.startswith("feedback attach:")]
            check(r.returncode == 0 and summary, summary[0] if summary else "the attach rules", "\n      ".join(bad[:10]))

print("check-feedback-attach: " + ("PASS" if failures == 0 else f"{failures} FAILED"))
sys.exit(0 if failures == 0 else 1)
