#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The performance trace (round 604, D3): one line a second, size-limited, sent with the log when the player asked for it.

Behaviour (swiftc; --require-swift makes its absence a failure):
  - app/Madeira/BCDPerfTraceCore.swift compiled with tests/host/bcd_perftrace_checks.swift: the row and its reading back, the frames of an
    interval (rate, mean and worst gap, a stall, a program that never presented), the cut (first 120 + newest 3480 of at most 3600),
    the file names, the store (what Send Log appends, the note for the comment box, keeping the newest 20), the digest;
  - LogUploadCore.pack's trailer is tested in check-log-upload.py.

  check-bcd-perftrace.py [--require-swift]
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


# ---- behaviour --------------------------------------------------------------------------------------------------
swiftc = shutil.which("swiftc")
if not swiftc:
    check(not args.require_swift, "swiftc on the host (behaviour checks)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-perftrace-") as t:
        t = Path(t)
        exe, sent = t / "run", t / "sent.txt"
        b = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(exe), str(APP / "BCDPerfTraceCore.swift"),
                            str(R / "tests/host/bcd_perftrace_checks.swift")], capture_output=True, text=True)
        check(b.returncode == 0, "the trace core and its checks compile on the host", b.stderr[-1500:])
        if b.returncode == 0:
            r = subprocess.run([str(exe), str(sent)], capture_output=True, text=True)
            oks = [l for l in r.stdout.splitlines() if l.startswith("ok")]
            bad = [l for l in r.stdout.splitlines() if l.startswith("FAIL") or l.startswith("     ")]
            check(r.returncode == 0 and len(oks) >= 30, f"the trace rules: {len(oks)} checks", "\n      ".join(bad[:12]))

print("PASS: performance trace" if failures == 0 else f"FAILED: performance trace ({failures})")
sys.exit(1 if failures else 0)
