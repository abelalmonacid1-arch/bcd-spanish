#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 sky9662: from thebcd69/bcd-games pull request #69
"""Floating sticks and six more built-in touch layouts (Porthole port, item 9). No iPhone."""
from pathlib import Path
import os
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


def block(text, start):
    i = text.index(start)
    depth = 0
    for j in range(text.index("{", i), len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
    raise ValueError(start)


content = (APP / "ContentView.swift").read_text()
touch = (APP / "TouchGamepad.swift").read_text()
presets = (APP / "TouchControlPresets.swift").read_text()

# ---- 1. behaviour
actions = content[content.index("enum ControlAction: Codable"):content.index("final class TouchControlsModel")]
pure_touch = touch.split("// MARK: - Pure touch state", 1)[1].split("// MARK: - UIKit touch lifetime", 1)[0]
pure_touch = pure_touch[pure_touch.index("struct GamepadSample"):]
pure = presets.split("// MARK: - Pure preset state", 1)[1].split("// MARK: - Persistence", 1)[0]
pure = pure[pure.index("struct ControlPreset"):]
swiftc = os.environ.get("SWIFTC") or shutil.which("swiftc")
if not swiftc:
    check("swiftc for the behaviour checks", "--require-swift" not in sys.argv)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-touch-floating-") as tmp:
        main = Path(tmp) / "main.swift"
        floating = block((APP / "BCDFloatingStick.swift").read_text(), "enum BCDFloatingStick {")
        main.write_text("import Foundation\n#if canImport(CoreGraphics)\nimport CoreGraphics\n#endif\n" + actions + pure_touch + pure + floating + "\n"
                        + (R / "tests/host/bcd_touch_floating_checks.swift").read_text())
        exe = Path(tmp) / "run"
        r = subprocess.run([swiftc, "-O", str(main), "-o", str(exe)], capture_output=True, text=True)
        if check("the geometry and the layouts compile on the host", r.returncode == 0, (r.stderr or r.stdout)[-3000:]):
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL"):
                    print("  " + line)
            n = sum(1 for l in r.stdout.splitlines() if l.startswith("PASS"))
            check(f"the Swift harness: {n} checks, none failing", r.returncode == 0 and "ALL PASS" in r.stdout, r.stdout[-1500:])


print("FAILED: floating sticks" if failures else "PASS: floating sticks and more layouts")
sys.exit(1 if failures else 0)
