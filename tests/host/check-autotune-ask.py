#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Auto-tune's "Ask before trying a fix" (Porthole port, item 10; app/Madeira/AutoTuneAsk.swift). No iPhone."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
failures = []


def check(what, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + what + (f"\n      {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(what)
    return cond


# ---- 1. behaviour
swiftc = shutil.which("swiftc")
if not swiftc:
    check("swiftc for the behaviour checks", "--require-swift" not in sys.argv)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-autotune-ask-") as tmp:
        exe = Path(tmp) / "bcd-autotune-ask-checks"
        r = subprocess.run([swiftc, "-parse-as-library", "-swift-version", "5", "-o", str(exe), str(APP / "AutoTuneCore.swift"),
                            str(APP / "AutoTuneAsk.swift"), str(R / "tests/host/bcd_autotune_ask_checks.swift")], capture_output=True, text=True)
        if check("AutoTuneAsk.swift compiles with auto-tune's core and its harness", r.returncode == 0, (r.stderr or r.stdout)[-3000:]):
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL"):
                    print("  " + line)
            n = sum(1 for l in r.stdout.splitlines() if l.startswith("PASS"))
            check(f"the Swift harness: {n} checks, none failing", r.returncode == 0 and "ALL PASS" in r.stdout, r.stdout[-1500:])


print("FAILED: ask before trying a fix" if failures else "PASS: ask before trying a fix")
sys.exit(1 if failures else 0)
