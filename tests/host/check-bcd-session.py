#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""BCD's in-game layer (app/Madeira/BCDSession.swift, BCDStartingScreen.swift, BCDPerformanceOverlay.swift,
BCDSessionFeel.swift, Library.swift): the Dock start's steps and notes, the performance overlay's readings,
the controller's commands for the in-game menu and the session line's place, compiled and run on the host;
and the preview app builds without the engine.

  check-bcd-session.py [--require-swift] [--require-preview]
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
ap.add_argument("--require-preview", action="store_true")
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + detail) if detail and not cond else ""))
    if not cond:
        failures += 1


def block(text, header):
    """The text from `header` to the brace that closes its first opening brace."""
    p = text.index(header)
    a = text.index("{", p)
    n, b = 1, a + 1
    while n:
        n += (text[b] == "{") - (text[b] == "}")
        b += 1
    return text[p:b]


VIEWS = ["BCDSession.swift", "BCDStartingScreen.swift", "BCDPerformanceOverlay.swift"]
src = {name: (APP / name).read_text() for name in VIEWS}
library = (APP / "Library.swift").read_text()


# ---- behaviour ------------------------------------------------------------------------------------
swiftc = shutil.which("swiftc")
if not swiftc:
    check(not args.require_swift, "swiftc on the host (behaviour checks)")
else:
    starting_src = src["BCDStartingScreen.swift"]
    overlay_src = src["BCDPerformanceOverlay.swift"]
    dock = (APP / "DockStartScreen.swift").read_text()
    rules = dock[dock.index("// MARK: - Rules"):dock.index("// MARK: - Model")]
    harness = "import Foundation\n"
    harness += "enum BCDSessionTone: Equatable { case normal, soft, good, warm, hot }\n"
    harness += block(starting_src, "enum BCDStartStep: String, CaseIterable {") + "\n"
    harness += block(starting_src, "struct BCDStartNote: Identifiable, Equatable {") + "\n"
    harness += block(starting_src, "enum BCDDockStart {") + "\n"
    harness += block(overlay_src, "struct BCDReading: Identifiable, Equatable {") + "\n"
    harness += block(overlay_src, "enum BCDFrameRate {") + "\n"
    harness += "#if canImport(CoreGraphics)\nimport CoreGraphics\n#endif\n" + block(src["BCDSession.swift"], "enum BCDSessionLinePlace {") + "\n"
    harness += rules + "\n"
    lc = block(library, "final class LibraryController: ObservableObject, @unchecked Sendable {")
    # Round 604: the controller's chord (hold Start / hold Home) types LibraryController.sample reads.
    feel = (APP / "BCDSessionFeel.swift").read_text()
    for header in ("struct BCDFeelChoice: Equatable {", "enum BCDMenuChord: String, CaseIterable {", "struct BCDChordTracker {", "enum BCDChordSetting {"):
        harness += block(feel, header) + "\n"
    harness += """
#if canImport(Combine)
import Combine
#endif
enum MadeiraConfig {
    static var hold = false
    static func flag(_ name: String, fallback: Bool = true) -> Bool { name == "MADEIRA_MENU_HOME_HOLD" ? hold : fallback }
}
""" + lc.replace("static let homeHold", "static var homeHold") + "\n"
    harness += r'''
var failed = 0
func expect(_ c: Bool, _ what: String) { print((c ? "PASS: " : "FAIL: ") + what); if !c { failed += 1 } }

// The classic text for a report, and the step BCD shows for it: the same order of precedence.
let cases: [([String: String], Bool, String?, Bool, Double, String?, BCDStartStep, String)] = [
    (["launch-option-invalid": "1", "launch-client-error": "0"], false, nil, false, 0, nil, .launching, "launch option"),
    (["launch-update-wait": "1", "probe-start-bits": "1"], false, nil, false, 0, nil, .waiting, "update"),
    (["launch-update-wait": "1", "launch-update-ready": "1", "launch-client-error": "0"], false, nil, false, 0, nil, .launching, "update ready"),
    (["launch-session-wait": "1", "launch-client-error": "35"], false, nil, false, 0, nil, .waiting, "session elsewhere"),
    (["launch-config-wait": "1", "launch-client-error": "22"], false, nil, false, 0, nil, .waiting, "configuration"),
    (["launch-client-error": "0", "probe-start-bits": "1", "session-authenticated-online": "1"], false, nil, false, 0, nil, .launching, "launch accepted"),
    (["ceg-request": "1", "session-requested-app-listed": "1"], false, nil, false, 0, nil, .preparing, "executable"),
    (["ceg-request": "1", "ceg-result": "0", "session-requested-app-listed": "1"], false, nil, false, 0, nil, .launching, "executable ready"),
    (["session-offline-listed": "1"], false, nil, false, 0, nil, .launching, "offline licence"),
    (["session-offline-logon-result": "1"], false, nil, false, 0, nil, .checking, "offline sign-in"),
    (["session-offline-requested": "1"], false, nil, false, 0, nil, .signingIn, "offline asked"),
    (["session-requested-app-listed": "1", "session-authenticated-online": "1"], false, nil, false, 0, nil, .launching, "licence confirmed"),
    (["session-authenticated-online": "1", "probe-start-bits": "1"], false, nil, false, 0, nil, .checking, "signed in"),
    (["session-native-token-submitted": "1", "probe-start-bits": "1"], false, nil, false, 0, nil, .signingIn, "signing in"),
    (["probe-start-bits": "1"], true, nil, false, 0, nil, .connecting, "host started"),
    ([:], false, nil, false, 0, nil, .starting, "host starting"),
    ([:], false, nil, false, 31, nil, .starting, "host slow"),
    ([:], true, "Installing 1 of 2", false, 0, nil, .installing, "installs"),
    ([:], true, nil, true, 0, nil, .starting, "installs done"),
    ([:], true, "Done", true, 0, "closing", .installing, "installs only"),
]
for (fields, installers, progress, finished, waited, hint, step, what) in cases {
    let classic = DockStartStatus.text(fields, installers: installers, installerProgress: progress, installsFinished: finished,
                                       waited: waited, restartHint: hint)
    let read = BCDDockStart.read(fields, installers: installers, installerProgress: progress, installsFinished: finished,
                                 waited: waited, restartHint: hint)
    expect(read.step == step, "Dock start, \(what): \(read.step.word) (classic: \(classic.replacingOccurrences(of: "\n", with: " ")))")
}
let slow = BCDDockStart.read([:], installers: false, installerProgress: nil, installsFinished: false, waited: 31)
expect(slow.notes.contains { $0.id == "slow" } && BCDDockStart.read([:], installers: false, installerProgress: nil,
       installsFinished: false, waited: 5).notes.isEmpty, "a slow Dock start says so after 30 s, not before")
// round 669 (agent B S13): the slow sign-in note's condition: sent and unanswered, online or offline
expect(BCDDockStart.signingIn(["session-logon-start-result": "1", "probe-start-bits": "1"])
       && BCDDockStart.signingIn(["session-native-token-submitted": "1"])
       && !BCDDockStart.signingIn(["session-logon-start-result": "1", "session-authenticated-online": "1"])
       && !BCDDockStart.signingIn(["session-logon-start-result": "1", "session-offline-fallback": "0"])
       && !BCDDockStart.signingIn(["session-logon-start-result": "1", "session-offline-requested": "1"])
       && !BCDDockStart.signingIn(["probe-start-bits": "1"]) && BCDDockStart.signInSlowAfter == 45,
       "a Steam sign-in that was sent and has no answer, online or offline, is what the slow sign-in note waits on (45 s)")
let progress = BCDDockStart.read([:], installers: true, installerProgress: "Installing 1 of 2", installsFinished: false, waited: 0)
expect(progress.notes.first?.text == "Installing 1 of 2", "the installs' own progress is a note")
let hint = BCDDockStart.read([:], installers: true, installerProgress: nil, installsFinished: true, waited: 0, restartHint: "closing")
expect(hint.notes.contains { $0.text == "closing" }, "a start that only runs the installs says what comes next")
expect(Set(BCDStartStep.allCases.map(\.word)).count == BCDStartStep.allCases.count, "every step has its own word")

func steady(_ fps: Double, seconds: Double) -> [(t: Double, count: UInt64)] {
    stride(from: 0.0, through: seconds, by: 0.5).map { (t: $0, count: UInt64(($0 * fps).rounded(.down))) }
}
expect(abs(BCDFrameRate.fps(steady(60, seconds: 3)) - 60) < 1.5, "60 FPS reads as 60")
let nineteen = BCDFrameRate.fps(steady(19, seconds: 3))
expect(abs(nineteen - 19) < 1.2, "19 FPS reads as 19, not a step of 5 (\(nineteen))")
expect(BCDFrameRate.fps([(0, 5), (0.5, 5), (1.0, 5)]) == 0 && BCDFrameRate.fps([(0, 5)]) == 0, "no frames: 0")
expect(BCDFrameRate.tone(60) == .good && BCDFrameRate.tone(35) == .warm && BCDFrameRate.tone(5) == .hot && BCDFrameRate.tone(0) == .soft,
       "the reading's colour follows the rate")
let parts = ["58 FPS", "17.2 ms", "CPU 41% (top 96%)", "GPU 63% (10.8 ms)", "2310 MB", "82%", "Warm"].enumerated()
    .map { BCDReading(id: String($0.offset), text: $0.element) }
let lines = BCDFrameRate.lines(parts, characters: 40)
expect(lines.flatMap { $0 }.count == parts.count && lines.allSatisfy { l in l.map(\.text.count).reduce(0, +) + 3 * (l.count - 1) <= 40 || l.count == 1 },
       "readings are packed into lines that fit")

// The Home hold: opt-in, once per hold of half a second.
var got: [String] = []
func pump() { RunLoop.main.run(until: Date().addingTimeInterval(0.05)) }
MadeiraConfig.hold = false
LibraryController.homeHold = false
let off = LibraryController()
#if canImport(Combine)
var subs: [AnyCancellable] = []
subs.append(off.commands.sink { got.append($0) })
#endif
off.configure(enabled: true, ownsInput: false)
off.sample(buttons: 0x0400, lx: 0, ly: 0); Thread.sleep(forTimeInterval: 0.6); off.sample(buttons: 0x0400, lx: 0, ly: 0); pump()
expect(!got.contains("home"), "off: holding Home does nothing")
LibraryController.homeHold = true
let on = LibraryController()
got = []
#if canImport(Combine)
subs.append(on.commands.sink { got.append($0) })
#endif
on.configure(enabled: true, ownsInput: false)
on.sample(buttons: 0x0400, lx: 0, ly: 0); Thread.sleep(forTimeInterval: 0.2); on.sample(buttons: 0x0400, lx: 0, ly: 0); pump()
expect(!got.contains("home"), "on: a short press is not a hold")
Thread.sleep(forTimeInterval: 0.4); on.sample(buttons: 0x0400, lx: 0, ly: 0); on.sample(buttons: 0x0400, lx: 0, ly: 0); pump()
expect(got.filter { $0 == "home" }.count == 1, "on: half a second held sends home once")
on.sample(buttons: 0, lx: 0, ly: 0); on.sample(buttons: 0x0400, lx: 0, ly: 0); Thread.sleep(forTimeInterval: 0.55)
on.sample(buttons: 0x0400, lx: 0, ly: 0); pump()
expect(got.filter { $0 == "home" }.count == 2, "on: a new hold sends it again")
on.sample(buttons: 0x30, lx: 0, ly: 0); pump()
expect(got.last == "menu", "Back + Start still opens the menu")

// Round 604, the in-game menu's "Open this menu from a controller with": Back + Start is the default; hold Start and hold Home are chosen.
BCDChordSetting.mode = .backStart
LibraryController.homeHold = false
let plain = LibraryController()
got = []
#if canImport(Combine)
subs.append(plain.commands.sink { got.append($0) })
#endif
plain.configure(enabled: true, ownsInput: false)
plain.sample(buttons: 0x0010, lx: 0, ly: 0); Thread.sleep(forTimeInterval: 0.95); plain.sample(buttons: 0x0010, lx: 0, ly: 0); pump()
plain.sample(buttons: 0x0400, lx: 0, ly: 0); Thread.sleep(forTimeInterval: 0.6); plain.sample(buttons: 0x0400, lx: 0, ly: 0); pump()
expect(got.isEmpty, "default: holding Start or Home opens nothing")
BCDChordSetting.mode = .holdStart
let startHold = LibraryController()
got = []
#if canImport(Combine)
subs.append(startHold.commands.sink { got.append($0) })
#endif
startHold.configure(enabled: true, ownsInput: false)
startHold.sample(buttons: 0x0010, lx: 0, ly: 0); Thread.sleep(forTimeInterval: 0.3); startHold.sample(buttons: 0x0010, lx: 0, ly: 0); pump()
expect(got.isEmpty, "hold Start: a short press reaches the game and opens nothing")
Thread.sleep(forTimeInterval: 0.6); startHold.sample(buttons: 0x0010, lx: 0, ly: 0); startHold.sample(buttons: 0x0010, lx: 0, ly: 0); pump()
expect(got == ["menu"], "hold Start: 0.8 s held opens the menu, once")
startHold.configure(enabled: true, ownsInput: true)
startHold.sample(buttons: 0, lx: 0, ly: 0)
startHold.sample(buttons: 0x0010, lx: 0, ly: 0); Thread.sleep(forTimeInterval: 0.95); startHold.sample(buttons: 0x0010, lx: 0, ly: 0); pump()
expect(got.filter { $0 == "menu" }.count == 2, "hold Start: while the menu is open Start is the menu's own button (one press, no hold)")
BCDChordSetting.mode = .holdGuide
let guide = LibraryController()
got = []
#if canImport(Combine)
subs.append(guide.commands.sink { got.append($0) })
#endif
guide.configure(enabled: true, ownsInput: false)
guide.sample(buttons: 0x0400, lx: 0, ly: 0); Thread.sleep(forTimeInterval: 0.6); guide.sample(buttons: 0x0400, lx: 0, ly: 0); pump()
expect(got == ["home"], "hold Home (chosen in the menu): half a second held sends home once")
BCDChordSetting.mode = .backStart

// The session line and the menu button (the button's frame as BCDDraggable reports it: 44 pt, 8 pt from the screen's edge).
func line(_ w: CGFloat, _ h: CGFloat, top: CGFloat, button: CGRect) -> (CGFloat, CGFloat) {
    let p = BCDSessionLinePlace.of(viewport: CGSize(width: w, height: h), top: top, button: button)
    return (p.width, p.top)
}
expect(line(375, 667, top: 32, button: CGRect(x: 323, y: 28, width: 44, height: 44)) == (255, 32),
       "an upright iPhone SE: the line ends 8 pt short of the menu button in the corner")
expect(line(375, 667, top: 32, button: CGRect(x: 8, y: 28, width: 44, height: 44)) == (255, 32),
       "the button moved to the other corner: the same, mirrored")
expect(line(375, 667, top: 32, button: CGRect(x: 165, y: 28, width: 44, height: 44)) == (335, 80),
       "the button dragged to the middle: the line goes 8 pt below it")
expect(line(375, 667, top: 32, button: CGRect(x: 323, y: 300, width: 44, height: 44)) == (335, 32),
       "the button dragged down the side: the old place")
expect(line(375, 667, top: 32, button: .zero) == (335, 32), "no button (the starting screen, a menu): the old place")
expect(line(667, 375, top: 12, button: CGRect(x: 615, y: 8, width: 44, height: 44)) == (520, 12),
       "an iPhone SE held sideways: the old place")
expect(line(874, 402, top: 12, button: CGRect(x: 822, y: 44, width: 44, height: 44)) == (520, 12),
       "an iPhone 17 Pro held sideways: the old place")
expect(line(744, 1133, top: 36, button: CGRect(x: 692, y: 32, width: 44, height: 44)) == (520, 36),
       "an upright iPad mini: the old place")
exit(failed == 0 ? 0 : 1)
'''
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "session.swift"
        path.write_text(harness)
        exe = Path(tmp) / "session"
        r = subprocess.run([swiftc, "-O", "-o", str(exe), str(path)], capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[-4000:])
            check(False, "behaviour harness builds")
        else:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
            sys.stdout.write(r.stdout)
            if r.returncode:
                sys.stdout.write(r.stderr[-2000:])
                check(False, "behaviour harness")

# ---- preview build ---------------------------------------------------------------------------------
if shutil.which("xcrun") and sys.platform == "darwin":
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([sys.executable, str(R / "tools/ui-preview.py"), "--build-only", "--out", tmp], capture_output=True, text=True)
        check(r.returncode == 0, "the preview app builds without the engine", (r.stdout + r.stderr)[-3000:])
else:
    check(not args.require_preview, "Xcode on the host (the preview build)")

print("check-bcd-session:", "FAIL" if failures else "PASS")
sys.exit(1 if failures else 0)
