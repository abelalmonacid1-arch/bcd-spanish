#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The in-game menu items, run on the host. The Swift part compiles bcd_menu_items_checks.swift with the plain Swift files behind the items
(per-game session settings, gestures help, magnifier, windows and processes, Wine debug-channel presets, whose channels are looked up in the
Wine source) and the guest layout of GuestDisplay.swift. The C part runs the Pause gate and the frame ring under the address/undefined and
thread sanitizers.

  check-bcd-menu-items.py [--require-swift]
"""
import argparse
import os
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


read = lambda p: Path(p).read_text()
harness = read(R / "tests/host/bcd_menu_items_checks.swift")

# ---- 1. behaviour in Swift --------------------------------------------------------------------------------------------------------------------------
swift = shutil.which("xcrun")
wine_src = Path(os.environ.get("WINE_SRC", R / "wine"))
if not (wine_src / "dlls").is_dir():
    wine_src = Path.home() / "madeira-bcd/wine"
if not swift:
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        guest = read(APP / "GuestDisplay.swift")
        layout = guest[guest.index("/// How the guest surface is mapped into the view"):guest.index("/// The session default of the guest")]
        (t / "GuestLayout.swift").write_text("import Foundation\nimport CoreGraphics\n\n" + layout)
        (t / "main.swift").write_text(harness)
        files = [str(t / "main.swift"), str(t / "GuestLayout.swift")] + [str(APP / f"{n}.swift") for n in
                 ("BCDSessionFeel", "BCDOrientation", "BCDGestureHelp", "BCDMagnifier", "BCDWindows", "BCDDebugChannels")]
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(t / "run")] + files, capture_output=True, text=True)
        check(r.returncode == 0, "the plain Swift files and the harness compile on the host", r.stdout + r.stderr)
        check((wine_src / "dlls").is_dir(), "the Wine source was there for the channel names", str(wine_src))
        if r.returncode == 0:
            run_args = [str(t / "run")] + ([str(wine_src)] if (wine_src / "dlls").is_dir() else [])
            r = subprocess.run(run_args, capture_output=True, text=True)
            out = r.stdout
            for line in out.splitlines():
                if line.startswith("FAIL"):
                    check(False, line[6:])
            n_pass = sum(1 for line in out.splitlines() if line.startswith("PASS"))
            check(r.returncode == 0 and "ALL PASS" in out and n_pass >= 100, f"the behaviour harness: {n_pass} checks, none failing", out[-1500:] + r.stderr[-800:])

# ---- 2. the gate in C ---------------------------------------------------------------------------------------------------------------------------------
clang = shutil.which("clang")
if not clang:
    check("clang is here for the gate test", not args.require_swift)
else:
    for san in ("address,undefined", "thread"):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "gate"
            r = subprocess.run([clang, "-std=c11", "-g", "-O1", f"-fsanitize={san}", f"-I{APP}", str(R / "tests/host/bcd_pause_gate_test.c"),
                                str(APP / "BCDFrameRing.c"), str(APP / "BCDPauseGate.c"), "-o", str(exe), "-lpthread"], capture_output=True, text=True)
            check(r.returncode == 0, f"the gate test compiles under {san}", r.stderr)
            if r.returncode == 0:
                r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
                check(r.returncode == 0 and "ALL PASS" in r.stdout, f"the gate holds the presenting thread and lets it go ({san})", r.stdout + r.stderr)

print("ALL PASS" if failures == 0 else f"{failures} FAILED")
sys.exit(1 if failures else 0)
