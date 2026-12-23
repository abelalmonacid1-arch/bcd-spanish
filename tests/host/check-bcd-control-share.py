#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Shareable control layouts (round 604, C11): a layout as a small file, a file as a new layout.

Behaviour (swiftc; --require-swift makes its absence a failure): app/Madeira/BCDControlShareCore.swift compiled with
tests/host/bcd_control_share_checks.swift: a good file, the export read back, every refusal (not JSON, no marker, a newer format, no controls,
more than 120, over 256 KB, a bad position, scale, action, text, nesting), fresh ids, names (safe, unique, 40 characters), file names.

  check-bcd-control-share.py [--require-swift]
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
    with tempfile.TemporaryDirectory(prefix="bcd-control-share-") as t:
        exe = Path(t) / "run"
        b = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(exe), str(APP / "BCDControlShareCore.swift"),
                            str(R / "tests/host/bcd_control_share_checks.swift")], capture_output=True, text=True)
        check(b.returncode == 0, "the core and its checks compile on the host", b.stderr[-1500:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            oks = [l for l in r.stdout.splitlines() if l.startswith("ok")]
            bad = [l for l in r.stdout.splitlines() if l.startswith("FAIL") or l.startswith("     ")]
            check(r.returncode == 0 and len(oks) >= 20, f"the layout file rules: {len(oks)} checks", "\n      ".join(bad[:10]))

print("PASS: shareable control layouts" if failures == 0 else f"FAILED: shareable control layouts ({failures})")
sys.exit(1 if failures else 0)
