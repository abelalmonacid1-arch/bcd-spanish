#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The performance HUD (round 603; docs/BCD-UI-ARCHITECTURE.md; design: the Winlator-family study, section 3): Off, four finished layouts
(1 Pulse, 2 Strip, 3 Tune, 4 Report) and a Custom one, the frame-time ring that feeds it and the session summary, and where it sits.

Behaviour (every host with swiftc / cc; --require-swift makes a missing swiftc a failure):
  - app/Madeira/BCDHUDCore.swift compiled with tests/host/bcd_hud_checks.swift: the layouts and their words, an old overlay becoming
    the same readings (nothing changes on a working game), what is stored, the frame arithmetic (60, 19 and 1 fps, the lows, the graph),
    the colours, the rows of every layout against the design, and the placement on a phone held sideways, upright, a 4:3 window, a
    near-square one and a resized window (only the window's size and safe area decide; nothing names a device);
  - app/Madeira/BCDFrameRing.c compiled with tests/host/bcd_frame_ring_test.c under the address and undefined-behaviour sanitizers and
    the thread sanitizer: the ring, the histogram, the stalls, many presenting threads at once, and what one present costs.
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


CORE, RING_C = "BCDHUDCore.swift", "BCDFrameRing.c"

# ---- behaviour --------------------------------------------------------------------------------------------------
swiftc = shutil.which("swiftc")
if not swiftc:
    check(not args.require_swift, "swiftc on the host (behaviour checks)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-hud-") as t:
        exe = Path(t) / "run"
        b = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(exe), str(APP / CORE), str(R / "tests/host/bcd_hud_checks.swift")],
                           capture_output=True, text=True)
        check(b.returncode == 0, "the core and its checks compile on the host", b.stderr[-1500:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            lines = [l for l in r.stdout.splitlines() if l.startswith(("ok   ", "FAIL"))]
            bad = [l for l in r.stdout.splitlines() if l.startswith("FAIL") or l.startswith("     ")]
            check(r.returncode == 0 and lines, f"the HUD's rules: {sum(l.startswith('ok') for l in lines)} checks", "\n      ".join(bad[:12]) + r.stderr[-300:])

cc = shutil.which("cc")
if not cc:
    check(not args.require_swift, "cc on the host (the ring)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-ring-") as t:
        for label, flags in (("address + undefined-behaviour sanitizers", ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]),
                             ("thread sanitizer", ["-fsanitize=thread"])):
            exe = Path(t) / ("ring-" + label.split()[0])
            b = subprocess.run([cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I" + str(APP)] + flags +
                               ["-o", str(exe), str(APP / RING_C), str(APP / "BCDPauseGate.c"), str(R / "tests/host/bcd_frame_ring_test.c"), "-lpthread"], capture_output=True, text=True)
            if b.returncode != 0 and "sanitize" in b.stderr:
                print(f"SKIP: the {label} is not available here")
                continue
            check(b.returncode == 0, f"the ring compiles with {label}", b.stderr[-800:])
            if b.returncode == 0:
                r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
                bad = [l for l in r.stdout.splitlines() if l.startswith("FAIL")]
                note = [l for l in r.stdout.splitlines() if l.startswith("note:")]
                check(r.returncode == 0 and not bad, f"the ring's tests pass under the {label}", "\n      ".join(bad) + r.stderr[-600:])
                for l in note:
                    print("      " + l)

print("check-bcd-hud: " + ("PASS" if failures == 0 else f"{failures} FAILED"))
sys.exit(0 if failures == 0 else 1)
