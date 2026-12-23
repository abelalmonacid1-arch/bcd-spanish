#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Henrique Rocha (iqui27): the iPhone Duo tabletop pose, from thebcd69/bcd-games pull request #31; GPL-3.0-only, modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""BCD's on-screen touch controls and their editor (app/Madeira/BCDTouch*.swift;
docs/BCD-UI-ARCHITECTURE.md).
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
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)) if detail and not cond else ""))
    if not cond:
        failures += 1


def block(text, header):
    p = text.index(header)
    a = text.index("{", p)
    n, b = 1, a + 1
    while n:
        n += (text[b] == "{") - (text[b] == "}")
        b += 1
    return text[p:b]


content = (APP / "ContentView.swift").read_text()
presets = (APP / "TouchControlPresets.swift").read_text()

live = (APP / "BCDTouchLive.swift").read_text()
# The classic control's input functions, frozen (tests/fixtures/classic-touch-control.swift.txt: verbatim from
# TouchControlButton in ContentView.swift at 0b287c31, deleted in wave 3, 2026-10-19).
CLASSIC_FIXTURE = (R / "tests/fixtures/classic-touch-control.swift.txt").read_text()


# ---- behaviour -----------------------------------------------------------------------------
SWIFTC = os.environ.get("SWIFTC") or shutil.which("swiftc")
if not SWIFTC:
    check(not args.require_swift, "swiftc for the behaviour checks", "not found")
else:
    actions = content[content.index("enum ControlAction: Codable"):content.index("final class TouchControlsModel")]
    pure_touch = (APP / "TouchGamepad.swift").read_text().split("// MARK: - Pure touch state", 1)[1].split("// MARK: - UIKit touch lifetime", 1)[0]
    pure_touch = pure_touch[pure_touch.index("struct GamepadSample"):]
    pure_presets = presets.split("// MARK: - Pure preset state", 1)[1].split("// MARK: - Persistence", 1)[0]
    pure_presets = pure_presets[pure_presets.index("struct ControlPreset"):]
    button = CLASSIC_FIXTURE
    classic_fns = "\n".join(block(button, f).replace("private func", "func")
                            for f in ("private func snap(", "private func stickKeys(", "private func applyStick(", "private func press("))
    # Keep the frozen wave-3 oracle file untouched while letting ControlAction carry newer actions added after wave 3.
    classic_fns = classic_fns.replace(
        "        case .pad:\n            break     // TouchPadSurface owns pad presses and cancellation.\n        }",
        "        case .pad:\n            break     // TouchPadSurface owns pad presses and cancellation.\n"
        "        case .mouseMiddle, .wheelUp, .wheelDown:\n            break     // build 1006 actions checked directly in bcd_touch_checks.swift\n        }",
    )
    classic = r'''
var classicLog: [String] = []
var classicTaps = 0
func winios_post_key(_ vk: Int32, _ down: Int32) { classicLog.append("key \(vk) \(down)") }
func winios_pointer(_ x: Int32, _ y: Int32, _ flags: UInt32, _ data: UInt32) { classicLog.append("mouse \(flags)") }
enum MetalBackedView { static func toggleKeyboard() { classicLog.append("keyboard") } }
struct UIImpactFeedbackGenerator {
    enum FeedbackStyle { case light }
    init(style: FeedbackStyle) {}
    func impactOccurred() { classicTaps += 1 }
}
/// TouchControlButton's own input functions, verbatim, on a class instead of SwiftUI state.
final class ClassicButton {
    let control: TouchControl
    let diameter: CGFloat
    var stickDir = -1
    init(control: TouchControl, diameter: CGFloat) { self.control = control; self.diameter = diameter }
''' + classic_fns + "\n}\n"
    core = (APP / "BCDTouchCore.swift").read_text()
    conversion = live.split("// MARK: - Stored controls <-> BCD's values", 1)[1].split("// MARK: - Input and edits", 1)[0]
    # The shared layout file's rules: a look travels in a shared file (bcd_touch_checks.swift exports and reads one back).
    share_core = (APP / "BCDControlShareCore.swift").read_text()
    checks = (R / "tests/host/bcd_touch_checks.swift").read_text()
    with tempfile.TemporaryDirectory(prefix="bcd-touch-") as tmp:
        main = Path(tmp) / "main.swift"
        header = "import Foundation\n#if canImport(CoreGraphics)\nimport CoreGraphics\n#endif\n"
        main.write_text(header + actions + pure_touch + pure_presets + classic
                        + core.replace("import Foundation\nimport CoreGraphics\n", "") + conversion
                        + share_core.replace("import Foundation\n", "") + checks)
        exe = Path(tmp) / "check"
        r = subprocess.run([SWIFTC, "-O", str(main), "-o", str(exe)], capture_output=True, text=True)
        check(r.returncode == 0, "the behaviour checks compile on the host", (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=600)
            for line in r.stdout.splitlines():
                print("  " + line)
            check(r.returncode == 0, "BCD's controls behave as the classic ones did", (r.stdout + r.stderr)[-2000:])

if failures:
    print(f"{failures} FAILED")
    sys.exit(1)
print("PASS: BCD's touch controls and editor")
