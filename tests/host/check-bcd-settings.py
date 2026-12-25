#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Paulo Eduardo Correa (pauloec): the native iPhone Duo interface (Liquid Glass, system tabs, controller navigation, Windows desktop on Home), from thebcd69/bcd-games pull request #43; GPL-3.0-only, modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
# Portions copyright 2026 creeper4004: colour profiles and Settings > Appearance, from thebcd69/bcd-games pull request #27; GPL-3.0-only, modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""BCD's Settings (app/Madeira/BCDSettings*.swift, docs/BCD-UI-ARCHITECTURE.md)."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app" / "Madeira"
failures = []


def check(cond, what, detail=""):
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + detail) if detail and not cond else ""))
    if not cond:
        failures.append(what)


def read(path):
    return Path(path).read_text()


# ---- 3. the preview build ---------------------------------------------------------------
if "--no-preview" in sys.argv:
    print("note: preview build skipped (--no-preview)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-settings-preview-") as out:
        r = subprocess.run([sys.executable, str(R / "tools" / "ui-preview.py"), "--build-only", "--out", out],
                           capture_output=True, text=True)
        check(r.returncode == 0 and (Path(out) / "BCDPreview.app" / "BCDPreview").exists(),
              "the preview app builds with Settings in it (no engine type reached a view)", (r.stdout + r.stderr)[-2000:])

# ---- 4 and 5. the controller and the words, driven on the Mac ----------------------------
catalog = read(APP / "ConfigCatalog.generated.swift")
shown = []
for m in re.finditer(r'ConfigOption\(key: "((?:[^"\\]|\\.)*)", title: "((?:[^"\\]|\\.)*)".*?note: "((?:[^"\\]|\\.)*)", '
                     r'choices: \[(.*?)\], sources:', catalog):
    key, title, note, choices = m.groups()
    shown.append({"key": key, "title": json.loads('"' + title + '"'), "note": json.loads('"' + note + '"'),
                  "labels": [json.loads('"' + l + '"') for l in re.findall(r'\("(?:[^"\\]|\\.)*", "((?:[^"\\]|\\.)*)"\)', choices)]})
check(len(shown) == catalog.count("ConfigOption(key:") and len(shown) > 100, f"the catalog's {len(shown)} options read for the word check")

DRIVER = r'''
import Foundation
enum BCDMove { case up, down, left, right }
extension Result { var failureValue: Failure? { if case .failure(let f) = self { return f } else { return nil } } }
var failed = false
func check(_ cond: Bool, _ what: String) {
    print((cond ? "ok   " : "FAIL ") + what)
    if !cond { failed = true }
}
typealias N = BCDSettingsNavigator
let all = BCDSettingsSection.allCases
let list = BCDSettingsID.list

// Side by side: down shows every section in turn; up returns.
var nav = N(mode: .split, selected: all[0])
var at: String? = list(all[0])
var seen = [all[0]]
for _ in 0..<(all.count + 3) {
    switch nav.move(.down, from: at) {
    case .select(let s): nav.selected = s; at = list(s); seen.append(s)
    case .focus(let id): at = id
    default: break
    }
}
check(seen == all, "split: down walks every section in order and shows each beside the list")
check(at == list(all[all.count - 1]), "split: down stops on the last section")
check(nav.back(from: at) == .close, "split: B on the list closes Settings")
var upSeen: [BCDSettingsSection] = []
for _ in 0..<(all.count + 3) {
    switch nav.move(.up, from: at) {
    case .select(let s): nav.selected = s; at = list(s); upSeen.append(s)
    case .focus(let id): at = id
    default: break
    }
}
check(upSeen == Array(all.reversed().dropFirst()), "split: up walks back through every section")
check(at == BCDSettingsID.done, "split: up from the first section reaches Done")
check(nav.move(.down, from: BCDSettingsID.done) == .focus(list(all[0])), "split: down from Done is the list again")
check(nav.back(from: BCDSettingsID.done) == .close, "split: B on Done closes Settings")

// Inside each section.
for s in all {
    let a = BCDSettingsID.control(s, "a"), b = BCDSettingsID.control(s, "b"), c = BCDSettingsID.control(s, "c")
    let n = N(mode: .split, selected: s, order: [a, b, c], adjustable: [b])
    check(n.move(.right, from: list(s)) == .enter(s, first: a), "split: right enters \(s.title) at its first control")
    check(n.move(.down, from: a) == .focus(b) && n.move(.down, from: b) == .focus(c) && n.move(.down, from: c) == .stay,
          "split: down walks \(s.title)'s rows and stops at the last")
    check(n.move(.up, from: c) == .focus(b) && n.move(.up, from: a) == .stay, "split: up walks back and stops at the first")
    check(n.move(.right, from: b) == .step(b, 1) && n.move(.left, from: b) == .step(b, -1), "split: left and right step a value row")
    check(n.move(.left, from: a) == .leave(s) && n.move(.right, from: a) == .stay, "split: left from a row is the list")
    check(n.back(from: c) == .leave(s) && n.back(from: list(s)) == .close, "split: B leaves \(s.title), then closes Settings")
    check(BCDSettingsID.section(a) == s && BCDSettingsID.section(list(s)) == s, "ids: \(s.title)'s controls are its own")
}
// A section with nothing listed yet (wired in later) is left to the nearest-control rule.
check(N(mode: .split, selected: .accounts).move(.right, from: list(.accounts)) == .pass, "split: an unlisted section's controls use the usual rule")

// Upright: the list pushes each section; B pops, then closes.
var up = N(mode: .stacked, selected: all[0])
at = list(all[0])
var walked = [all[0]]
for _ in 0..<(all.count + 3) {
    if case .focus(let id) = up.move(.down, from: at) { at = id; if let s = BCDSettingsID.listSection(id) { walked.append(s) } }
}
check(walked == all && at == list(all[all.count - 1]), "upright: down walks the whole list and stops on the last section")
for s in all {
    let first = BCDSettingsID.control(s, "first")
    var page = N(mode: .stacked, selected: s)
    check(page.move(.right, from: list(s)) == .enter(s, first: nil), "upright: right opens \(s.title)")
    page.pushed = true
    page.order = [first]
    check(page.move(.up, from: first) == .focus(BCDSettingsID.back), "upright: up from \(s.title)'s first row is Back")
    check(page.move(.down, from: BCDSettingsID.back) == .focus(first), "upright: down from Back is the first row")
    check(page.back(from: first) == .leave(s) && page.move(.left, from: first) == .leave(s), "upright: B and left pop \(s.title)")
    check(page.move(.down, from: list(s)) == .focus(first), "upright: a ring left on the list comes to the page")
    page.pushed = false
    check(page.back(from: list(s)) == .close, "upright: B on the list closes Settings")
}

// Persistent Settings has no modal Done control: no direction may lead to it.
for mode in [N.Mode.split, .stacked] {
    let native = N(mode: mode, selected: .accounts, hasDone: false)
    check(native.move(.up, from: list(.accounts)) == .stay,
          "native Settings: Up at the first section stays on a visible target")
    var detail = native
    detail.pushed = true
    check(detail.move(.right, from: BCDSettingsID.back) == .stay,
          "native Settings: Right from Back never targets removed Done")
}

// The words.
check(BCDSettingsText.key("env.MADEIRA_ONBOARDING") == "env.ONBOARDING", "a key is shown without the old name")
check(BCDSettingsText.realKey("env.ONBOARDING", known: ["env.MADEIRA_ONBOARDING"]) == "env.MADEIRA_ONBOARDING",
      "a key typed as shown is written as the real key")
check(BCDSettingsText.realKey("env.FEX_TSOENABLED", known: ["env.MADEIRA_ONBOARDING"]) == "env.FEX_TSOENABLED", "any other key stays as typed")
check(BCDSettingsText.matches("MADEIRA_PROMOTE", key: "env.MADEIRA_PROMOTE", title: "", note: "", category: "")
      && BCDSettingsText.matches("env.PROMOTE", key: "env.MADEIRA_PROMOTE", title: "", note: "", category: ""),
      "search finds an option by its real key and by its shown one")
// Round 624 (agent N S6): which log to offer when the newest holds no game
do {
    let now = Date(timeIntervalSince1970: 1_800_000_000)
    let app = BCDLogChoice.Item(name: "bcd-log.txt", modified: now, hasGame: false)
    let game1h = BCDLogChoice.Item(name: "Game.exe-1.txt", modified: now.addingTimeInterval(-3600), hasGame: true)
    let game25h = BCDLogChoice.Item(name: "Game.exe-2.txt", modified: now.addingTimeInterval(-25 * 3600), hasGame: true)
    let appPrev = BCDLogChoice.Item(name: "bcd-log.prev.txt", modified: now.addingTimeInterval(-60), hasGame: false)
    check(BCDLogChoice.gameLogToOffer([game1h, app], now: now) == nil && BCDLogChoice.gameLogToOffer([app, appPrev, game1h], now: now) == 2
          && BCDLogChoice.gameLogToOffer([app, game25h], now: now) == nil && BCDLogChoice.gameLogToOffer([app, appPrev], now: now) == nil
          && BCDLogChoice.gameLogToOffer([], now: now) == nil,
          "round 624: a newest log with no game offers the newest game log of the last day (none when the newest has a game, or no game log is that recent)")
}
check(BCDSettingsText.logName("bcd-log.txt") == "BCD's log, this run" && BCDSettingsText.logName("bcd-log.prev.txt") == "BCD's log, the run before",
      "BCD's own logs (bcd-log.txt, bcd-log.prev.txt) are named by what they are")
let data = try! Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
let options = try! JSONSerialization.jsonObject(with: data) as! [[String: Any]]
var left: [String] = []
for o in options {
    let words = [o["key"] as! String, o["title"] as! String, o["note"] as! String] + (o["labels"] as! [String])
    for w in words where BCDSettingsText.scrub(w).range(of: "madeira", options: .caseInsensitive) != nil { left.append(w) }
    let key = o["key"] as! String
    if !BCDSettingsText.matches(key, key: key, title: "", note: "", category: "") { left.append("search misses " + key) }
}
check(left.isEmpty, "the whole catalog, as All settings shows it, never says the old name (\(options.count) options)" + (left.isEmpty ? "" : ": \(left.prefix(3))"))

// Updates.
typealias U = BCDUpdateRules
check(U.isNewer("v0.1.580", version: "0.1.570", build: "570"), "updates: v0.1.580 is newer than 0.1.570")
check(!U.isNewer("v0.1.570", version: "0.1.570", build: "570"), "updates: the same release is not newer")
check(!U.isNewer("0.1.9", version: "0.1.10", build: "10") && U.isNewer("0.1.10", version: "0.1.9", build: "9"),
      "updates: numbers compare as numbers (0.1.9 is older than 0.1.10)")
check(U.isNewer("v0.2", version: "0.1.570", build: "570") && !U.isNewer("v0.1", version: "0.1.570", build: "570"),
      "updates: a shorter tag compares with zeros")
check(!U.isNewer("nightly", version: "0.1.570", build: "570"), "updates: a tag without numbers is never newer")
func answer(_ tag: String, _ page: String = "https://github.com/abelalmonacid1-arch/bcd-spanish/releases/tag/v0.1.580") -> Data {
    Data("{\"tag_name\": \"\(tag)\", \"html_url\": \"\(page)\"}".utf8)
}
check(BCDUpdateChecker.endpoint.absoluteString == "https://api.github.com/repos/abelalmonacid1-arch/bcd-spanish/releases/latest",
      "updates: checks releases in this repository")
if case .success(let r) = U.release(from: answer("v0.1.580"), status: 200) {
    check(r.version == "0.1.580" && r.page.absoluteString == "https://github.com/abelalmonacid1-arch/bcd-spanish/releases/tag/v0.1.580",
          "updates: the release's version without its v, and its page in this repository")
} else { check(false, "updates: a release is read") }
check(U.release(from: Data(), status: 404).failureValue == .noRelease, "updates: 404 (nothing published yet) is a quiet line")
check(U.release(from: Data("<html>".utf8), status: 200).failureValue == .unreadable, "updates: an unreadable answer is a quiet line")
check(U.release(from: answer("v9", "https://example.com/x"), status: 200).failureValue == .unreadable,
      "updates: a release page anywhere but github.com is refused")
check(U.release(from: Data(), status: 500).failureValue == .refused(500), "updates: another status is a quiet line")
let defaults = UserDefaults(suiteName: "bcd-settings-check-\(UUID().uuidString)")!
let checker = BCDUpdateChecker(defaults: defaults)
check(checker.autoCheck, "updates: Check automatically is on unless turned off")
checker.version = "0.1.570"
checker.build = "570"
var asked = 0
checker.fetch = { _ in asked += 1; throw URLError(.notConnectedToInternet) }
await checker.check()
check(checker.state == .failed(BCDUpdateFailure.offline.line) && !checker.showsChip, "updates: offline is one quiet line, no chip")
checker.fetch = { _ in asked += 1; return (Data(), 404) }
await checker.check()
check(checker.state == .failed(BCDUpdateFailure.noRelease.line), "updates: no release yet is one quiet line")
checker.fetch = { _ in asked += 1; return (answer("v0.1.570"), 200) }
await checker.check()
check(checker.state == .upToDate && !checker.showsChip, "updates: the same release is up to date, no chip")
checker.fetch = { _ in asked += 1; return (answer("v0.1.580"), 200) }
await checker.check()
check(checker.state == .updateAvailable && checker.latest?.version == "0.1.580" && checker.showsChip,
      "updates: a newer release shows the chip while checking automatically")
checker.autoCheck = false
check(!checker.showsChip && defaults.object(forKey: BCDUpdateChecker.autoCheckKey) as? Bool == false
      && BCDUpdateChecker.autoCheckKey == "bcd.updates.autoCheck", "updates: the chip only while Check automatically is on; the switch is kept")
asked = 0
checker.checkOnStart()
try? await Task.sleep(nanoseconds: 200_000_000)
check(asked == 0, "updates: no check at start while Check automatically is off")
checker.autoCheck = true
checker.checkOnStart()
checker.checkOnStart()
try? await Task.sleep(nanoseconds: 300_000_000)
check(asked == 1, "updates: one check per start at most")
exit(failed ? 1 : 0)
'''
swiftc = shutil.which("swiftc") or shutil.which("xcrun")
if not swiftc:
    check(sys.platform != "darwin", "swiftc for the controller and word checks")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-settings-core-") as work:
        work = Path(work)
        (work / "main.swift").write_text(DRIVER)
        (work / "catalog.json").write_text(json.dumps(shown))
        updates_src = read(APP / "BCDUpdates.swift")
        start, end = updates_src.index("// MARK: - Rules and checker"), updates_src.index("// MARK: - On screen")
        (work / "updates.swift").write_text("import Foundation\nimport Combine\n" + updates_src[start:end])
        cmd = ([swiftc] if swiftc.endswith("swiftc") else [swiftc, "swiftc"]) + [
            "-o", str(work / "drive"), str(APP / "BCDSettingsCore.swift"), str(work / "updates.swift"), str(work / "main.swift")]
        r = subprocess.run(cmd, capture_output=True, text=True)
        check(r.returncode == 0, "BCDSettingsCore.swift and BCDUpdates.swift's rules compile on their own (Foundation, Combine)", r.stderr[-2000:])
        if r.returncode == 0:
            r = subprocess.run([str(work / "drive"), str(work / "catalog.json")], capture_output=True, text=True)
            for line in r.stdout.splitlines():
                print("     " + line if line.startswith("ok") else line)
            check(r.returncode == 0, "the controller walks Settings as it should, and the words hold", r.stdout[-1500:] + r.stderr[-500:])


print("check-bcd-settings:", "FAIL" if failures else "PASS")
sys.exit(1 if failures else 0)
