#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""BCD's recommended settings as data, online (owner's decision, 2026-10-18).

recommended/recommendations.json is bundled with every build and served by the public repository
(GameRecommendationsList.swift reads it, GameRecommendationsSource.swift fetches and checks it).
The app's files are compiled and run:

  - the layout: unknown fields, wrong types, lines, minBuild / maxBuild;
  - the pipeline, with a stand-in network: offline and 404 keep the list in use (a 404 quietly),
    bad JSON, an unknown field, a removed rule or a lowered rule version are rejected and logged, an older or equal list is "up to date", a newer
    one is used, kept, and used again at the next start, a kept file that no longer reads is
    dropped for the built-in list, a newer built-in list wins over an older download, the start's
    check waits 6 hours after an answer, two refreshes share one fetch.

--require-swift turns a missing compiler into a failure.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'app' / 'Madeira'
JSON_PATH = ROOT / 'recommended' / 'recommendations.json'

parser = argparse.ArgumentParser()
parser.add_argument('--require-swift', action='store_true')
args = parser.parse_args()

failures = []


def check(what, ok, detail=''):
    print(('ok   ' if ok else 'FAIL ') + what + ('' if ok or not detail else f'\n     {detail}'))
    if not ok:
        failures.append(what)


def strict_json(data):
    """JSON with no key twice in an object (the app's reader would keep one of them silently)."""
    def pairs(items):
        keys = [k for k, _ in items]
        twice = sorted({k for k in keys if keys.count(k) > 1})
        if twice:
            raise ValueError(f'"{twice[0]}" twice in one object')
        return dict(items)
    return json.loads(data.decode('utf-8'), object_pairs_hook=pairs)


# ---- the files ----------------------------------------------------------------------------------
data = JSON_PATH.read_bytes()
try:
    doc = strict_json(data)
except ValueError as e:
    doc = None
    check('recommendations.json is JSON with no key twice in an object', False, str(e))
check('recommendations.json: format 1, a version, a date, rules ending with "standard"',
      bool(doc) and doc.get('format') == 1 and isinstance(doc.get('version'), int) and doc['version'] >= 1
      and re.fullmatch(r'\d{4}-\d{2}-\d{2}', doc.get('generated', '')) is not None and doc['rules'][-1]['id'] == 'standard')

# ---- the Swift fixture ------------------------------------------------------------------------
STUBS = r'''
import Foundation

final class LogStore {
    static let shared = LogStore()
    enum Level { case info, error }
    var lines: [(String, Level)] = []
    func log(_ message: String, level: Level = .info) { lines.append((message, level)) }
    func last(_ prefix: String) -> (String, Level)? { lines.last { $0.0.hasPrefix(prefix) } }
}

'''

MAIN = r'''
import Foundation

var failures = 0
func check(_ ok: Bool, _ what: String, line: Int = #line) {
    if !ok { print("FAILED (main.swift line \(line)): \(what)"); failures += 1 }
}
let env = ProcessInfo.processInfo.environment
let repoJSON = URL(fileURLWithPath: env["BCD_RECS_JSON"]!)
let work = URL(fileURLWithPath: env["BCD_RECS_WORK"]!, isDirectory: true)
let support = work.appendingPathComponent("support", isDirectory: true)
UserDefaults.standard.removeObject(forKey: RecommendationsSource.lastCheckKey)
RecommendationsStore.builtInURL = repoJSON
RecommendationsStore.directory = support
RecommendationsStore.build = 602
let builtInData = try! Data(contentsOf: repoJSON)

// MARK: 1. The built-in list

let builtInFile = try! RecommendationsFile.parse(builtInData)
let active = GameRecommendations.active
check(active.origin == .builtIn && active.version == builtInFile.version && active.rules.count == builtInFile.list(build: 602, origin: .builtIn).rules.count,   // round 632: three rules start with build 632
      "the app starts with the built-in list")

// MARK: 2. The layout

func object(_ data: Data) -> [String: Any] { try! JSONSerialization.jsonObject(with: data) as! [String: Any] }
func data(_ object: [String: Any]) -> Data { try! JSONSerialization.data(withJSONObject: object, options: [.prettyPrinted]) }
func edited(_ change: (inout [String: Any]) -> Void) -> Data {
    var o = object(builtInData)
    change(&o)
    return data(o)
}
func editRule(_ id: String, _ change: @escaping (inout [String: Any]) -> Void) -> Data {
    edited { o in
        var rules = o["rules"] as! [[String: Any]]
        let i = rules.firstIndex { $0["id"] as? String == id }!
        change(&rules[i])
        o["rules"] = rules
    }
}
func addLine(_ id: String, _ line: Any) -> Data { editRule(id) { r in r["config"] = (r["config"] as! [Any]) + [line] } }
enum Kind { case ok, format }
func kind(_ data: Data) -> Kind {
    do {
        _ = try RecommendationsFile.parse(data)
        return .ok
    } catch {
        return .format
    }
}
check(kind(builtInData) == .ok, "the built-in list")
check(kind(edited { $0["comment"] = "x" }) == .format, "an unknown top-level field")
check(kind(editRule("rdr2-steam") { $0["minbuild"] = 1 }) == .format, "an unknown rule field (a typo)")
check(kind(editRule("rdr2-steam") { $0["switches"] = ["avx": true, "metalfx": true] }) == .format, "an unknown switch")
check(kind(edited { $0["format"] = 2 }) == .format, "a format this build does not read")
check(kind(edited { o in o["rules"] = (o["rules"] as! [[String: Any]]).filter { $0["id"] as? String != "standard" } }) == .format,
      "no standard rule")
check(kind(editRule("standard") { $0["match"] = ["programs": [["name": "x.exe"]]] }) == .format, "a standard rule with a match")
check(kind(editRule("breakneck") { $0["match"] = [String: Any]() }) == .format, "a rule that matches nothing")
check(kind(editRule("rdr2-steam") { $0["switches"] = ["avx": 1] }) == .format, "1 for true")
check(kind(editRule("rdr2-steam") { $0["switches"] = ["fpsMode": 9] }) == .format, "an FPS mode that does not exist")
check(kind(editRule("rdr2-steam") { $0["switches"] = ["resolution": "huge"] }) == .format, "a resolution that is not WxH")
check(kind(editRule("rdr2-steam") { $0["switches"] = ["display": "zoom"] }) == .format, "a display mode that does not exist")
check(kind(editRule("rdr2-steam") { $0["version"] = "11" }) == .format, "a version as text")
check(kind(Data(String(decoding: builtInData, as: UTF8.self).replacingOccurrences(of: "\"version\": 17,", with: "\"version\": 17.5,")   /* rdr2-steam v17 (build 1009) */.utf8)) == .format,
      "a version that is not whole")
check(kind(editRule("breakneck") { $0["match"] = ["programs": [["name": #"C:\Games\breakneck.exe"#]]] }) == .format, "a program with a folder")
check(kind(editRule("breakneck") { $0["match"] = ["steamFolders": ["Breakneck"]] }) == .format, "a Steam folder not lowercased")
check(kind(addLine("breakneck", " swap-mb = 1024")) == .format && kind(addLine("breakneck", "swap-mb=1024")) == .format
      && kind(addLine("breakneck", "")) == .format && kind(addLine("breakneck", "swap-mb = 1\u{7}")) == .format,
      "lines that are not \"key = value\" as the lists write them")
check(kind(addLine("breakneck", "env.MADEIRA_WOW_RWX_PLAIN = 0")) == .format, "a key twice for the same builds")
check(kind(editRule("breakneck") { rule in
    let kept = (rule["config"] as! [Any]).filter { line in (line as? String) != "env.MADEIRA_WOW_RWX_PLAIN = 1" }
    rule["config"] = kept + [["line": "env.MADEIRA_WOW_RWX_PLAIN = 1", "maxBuild": 599], ["line": "env.MADEIRA_WOW_RWX_PLAIN = 0", "minBuild": 600]]
}) == .ok, "the same key for builds that do not overlap")
check(kind(addLine("breakneck", ["line": "swap-mb = 1024"])) == .format, "a line object without a build")
check(kind(addLine("breakneck", ["line": "swap-mb = 1024", "minBuild": 601, "maxBuild": 600])) == .format, "maxBuild below minBuild")
check(kind(addLine("breakneck", "# a comment the file may carry")) == .ok, "comments")
print("PASS: the layout (unknown fields, types, lines, builds)")

// MARK: 3. minBuild / maxBuild

let gated = try! RecommendationsFile.parse(editRule("breakneck") { r in
    r["config"] = (r["config"] as! [Any]) + [["line": "env.MADEIRA_FEX_AVX = 1", "minBuild": 601],
                                            ["line": "env.MADEIRA_LEAN_DIAG = 1", "maxBuild": 599]]
})
func breakneck(_ build: Int?) -> String { gated.list(build: build, origin: .builtIn).recommendations.first { $0.id == "breakneck" }!.config }
check(!breakneck(600).contains("FEX_AVX") && !breakneck(600).contains("LEAN_DIAG"), "build 600: neither")
check(breakneck(601).hasSuffix("env.MADEIRA_FEX_AVX = 1") && breakneck(599).hasSuffix("env.MADEIRA_LEAN_DIAG = 1"), "each its builds")
check(!breakneck(nil).contains("FEX_AVX") && !breakneck(nil).contains("LEAN_DIAG"), "an unknown build: no limited line")
let newRule = try! RecommendationsFile.parse(edited { o in
    var rules = o["rules"] as! [[String: Any]]
    rules.insert(["id": "new-game", "title": "New Game", "version": 1, "minBuild": 650, "match": ["programs": [["name": "newgame.exe"]]],
                  "config": ["# BCD's recommended settings for New Game.", "env.MADEIRA_FEX_AVX = 1"]], at: 0)
    o["rules"] = rules
})
check(newRule.list(build: 649, origin: .builtIn).match(windowsPath: #"C:\G\NewGame.exe"#, steamAppID: nil, fileExists: { _ in false }) == nil
      && newRule.list(build: 650, origin: .builtIn).match(windowsPath: #"C:\G\NewGame.exe"#, steamAppID: nil, fileExists: { _ in false })?.id == "new-game",
      "a rule's minBuild")
print("PASS: minBuild and maxBuild, for a line and a rule")

// MARK: 4. The pipeline, with a stand-in network

func online(_ json: Data) -> RecommendationsFetch { .ok(json: json) }
func bumped(_ version: Int, rdr2: Int? = nil) -> Data {
    var o = object(builtInData)
    o["version"] = version
    var rules = o["rules"] as! [[String: Any]]
    let i = rules.firstIndex { $0["id"] as? String == "rdr2-steam" }!
    rules[i]["version"] = rdr2 ?? (rules[i]["version"] as! Int) + 1
    rules[i]["config"] = (rules[i]["config"] as! [Any]) + ["env.MADEIRA_FREE_DELAY_MS = 0"]   // not a line rdr2-steam has (it pins MADEIRA_FEX_AVX = 0 since v11)
    o["rules"] = rules
    return data(o)
}
func fresh() {
    try? FileManager.default.removeItem(at: support)
    UserDefaults.standard.removeObject(forKey: RecommendationsSource.lastCheckKey)
    GameRecommendations.reload()
}
var fetches = 0
func source(_ answer: RecommendationsFetch) -> RecommendationsSource {
    RecommendationsSource(fetch: { fetches += 1; return answer })
}
func kept() -> Bool { FileManager.default.fileExists(atPath: RecommendationsStore.keptURL!.path) }
let v1 = builtInFile.version

fresh()
var s = source(.offline("The Internet connection appears to be offline."))
var r = await s.refresh()
check(r == .offline(version: v1, origin: .builtIn, notPublished: false) && s.lastChecked == nil
      && GameRecommendations.active.origin == .builtIn && LogStore.shared.last("[recs] offline") != nil, "offline: the built-in list stays")
check(r.message == "Offline: using the built-in list (list \(v1)).", r.message)

s = source(.notPublished)
r = await s.refresh()
let quiet = LogStore.shared.last("[recs] no online list yet (404)")
check(r == .offline(version: v1, origin: .builtIn, notPublished: true) && quiet?.1 == .info && s.lastChecked != nil
      && GameRecommendations.active.version == v1 && !kept(), "a 404: quietly the built-in list")
check(r.message == "No online list yet: using the built-in list (list \(v1)).", r.message)

let rejections: [(String, RecommendationsFetch)] = [
                       ("bad JSON", online(Data("{\"format\": 1, \"version\": 9".utf8))),
                       ("an unknown field", online(edited { o in
                           o["version"] = v1 + 1
                           o["comment"] = "x"
                       })),
                       ("a rule removed", online(edited { o in
                           o["version"] = v1 + 1
                           o["rules"] = (o["rules"] as! [[String: Any]]).filter { $0["id"] as? String != "breakneck" }
                       })),
                       ("a rule's version lowered", online(bumped(v1 + 1, rdr2: 9))),
                       ("a redirect elsewhere", .invalid("redirected to example.com"))]
for (what, answer) in rejections {
    fresh()
    LogStore.shared.lines.removeAll()
    s = source(answer)
    r = await s.refresh()
    guard case .rejected(let reason, let version) = r else { check(false, "\(what): \(r)"); continue }
    check(version == v1 && GameRecommendations.active.origin == .builtIn && GameRecommendations.active.version == v1 && !kept()
          && LogStore.shared.last("[recs] rejected the online list: ") != nil && r.message.hasPrefix("Rejected: ")
          && !reason.isEmpty, "\(what): rejected, the built-in list stays (\(reason))")
}
fresh()
s = source(online(builtInData))
r = await s.refresh()
check(r == .upToDate(version: v1) && r.message.hasPrefix("Up to date") && !kept(), "the same list online: up to date")

fresh()
var changes = 0
s = source(online(bumped(v1 + 1)))
s.onChange = { changes += 1 }
r = await s.refresh()
let rdr2Title = GameRecommendations.active.recommendations.first { $0.id == "rdr2-steam" }!.title
check(r == .updated(version: v1 + 1, changed: [rdr2Title]) && changes == 1 && kept(), "a newer list: in use, kept, the library told once")
check(r.message == "Updated to list \(v1 + 1): 1 change (\(rdr2Title)).", r.message)
check(GameRecommendations.active.origin == .downloaded && GameRecommendations.active.version == v1 + 1 && s.version == v1 + 1
      && s.origin == .downloaded && s.sourceDescription.hasPrefix("Downloaded: list \(v1 + 1)"), "the model shows it")
check(GameRecommendations.match(windowsPath: #"C:\Program Files (x86)\Steam\steamapps\common\Red Dead Redemption 2"#, steamAppID: nil,
                                fileExists: { _ in false })!.fileText.hasSuffix("env.MADEIRA_FREE_DELAY_MS = 0\n"), "games match the newer list")
s = source(online(bumped(v1 + 1)))
r = await s.refresh()
check(r == .upToDate(version: v1 + 1), "the same newer list again: up to date")
s = source(online(builtInData))
r = await s.refresh()
check(r == .upToDate(version: v1 + 1) && GameRecommendations.active.version == v1 + 1, "an older list online: the newer one stays")
s = source(.offline("timed out"))
r = await s.refresh()
check(r.message == "Offline: using the downloaded list (list \(v1 + 1)).", r.message)

GameRecommendations.reload()
check(GameRecommendations.active.origin == .downloaded && GameRecommendations.active.version == v1 + 1, "the next start uses the kept download")

fresh()
changes = 0
s = source(online(bumped(v1 + 1)))
s.idle = { false }
s.onChange = { changes += 1 }
r = await s.refresh()
check(GameRecommendations.active.origin == .builtIn && s.version == v1 && changes == 0 && kept()
      && LogStore.shared.last("[recs] a game is running: list v\(v1 + 1) is used from the next start") != nil,
      "a newer list that comes while a game runs is kept, not used: the running game's config does not change")
GameRecommendations.reload()
check(GameRecommendations.active.origin == .downloaded && GameRecommendations.active.version == v1 + 1, "the next start uses it")
var keptData = try! Data(contentsOf: RecommendationsStore.keptURL!)
keptData.removeLast(40)
try! keptData.write(to: RecommendationsStore.keptURL!)
GameRecommendations.reload()
check(GameRecommendations.active.origin == .builtIn && LogStore.shared.last("[recs] the kept download was not used") != nil,
      "a kept download that no longer reads: the built-in list")

fresh()
s = source(online(bumped(v1 + 1)))
_ = await s.refresh()
let newerBuiltIn = work.appendingPathComponent("newer-built-in.json")
try! bumped(v1 + 5).write(to: newerBuiltIn)
RecommendationsStore.builtInURL = newerBuiltIn
GameRecommendations.reload()
check(GameRecommendations.active.origin == .builtIn && GameRecommendations.active.version == v1 + 5, "an app update with a newer list wins over the download")
RecommendationsStore.builtInURL = repoJSON

fresh()
s = source(online(editRule("rdr2-steam") { r in r["minBuild"] = 700 }.replacingVersion(v1 + 1)))
r = await s.refresh()
check({ if case .rejected = r { return true }; return false }() && GameRecommendations.active.origin == .builtIn,
      "a list that would take a rule away from this build (its minBuild) is rejected")

fresh()
fetches = 0
let slow = RecommendationsSource(fetch: { fetches += 1; try? await Task.sleep(nanoseconds: 200_000_000); return .notPublished })
async let first = slow.refresh()
async let second = slow.refresh()
let both = await [first, second]
check(fetches == 1 && both[0] == both[1], "two refreshes at once share one fetch")

let now = Date()
check(RecommendationsSource.backgroundCheckDue(lastChecked: nil, now: now)
      && !RecommendationsSource.backgroundCheckDue(lastChecked: now.addingTimeInterval(-3600), now: now)
      && RecommendationsSource.backgroundCheckDue(lastChecked: now.addingTimeInterval(-7 * 3600), now: now)
      && RecommendationsSource.backgroundCheckDue(lastChecked: now.addingTimeInterval(3600), now: now),
      "the start's check: none within 6 hours of an answer (a clock set back does not stop it)")
fresh()
UserDefaults.standard.set(Date().addingTimeInterval(-3600).timeIntervalSince1970, forKey: RecommendationsSource.lastCheckKey)
fetches = 0
RecommendationsSource.shared.fetch = { fetches += 1; return .notPublished }
RecommendationsSource.start(idle: { true }, onChange: { })
RecommendationsSource.start(idle: { true }, onChange: { })
try? await Task.sleep(nanoseconds: 300_000_000)
check(fetches == 0, "an answer an hour ago: the start does not ask")
print("PASS: offline and 404 keep the list (quietly), bad JSON, unknown fields, removed or "
      + "lowered rules are rejected, older lists are up to date, a newer one is used, kept and read again (while a game runs: "
      + "kept for the next start), a broken kept file falls back, a newer build wins, one fetch at a time, 6 hours between "
      + "the start's checks")

UserDefaults.standard.removeObject(forKey: RecommendationsSource.lastCheckKey)
exit(failures == 0 ? 0 : 1)
'''

EXTRAS = r'''
import Foundation

extension Data {
    /// The JSON with its top-level "version" set (the test's lists).
    func replacingVersion(_ version: Int) -> Data {
        var o = try! JSONSerialization.jsonObject(with: self) as! [String: Any]
        o["version"] = version
        return try! JSONSerialization.data(withJSONObject: o, options: [.prettyPrinted])
    }
}
'''

with tempfile.TemporaryDirectory(prefix='bcd-remote-recs-') as directory:
    tmp = Path(directory)
    compiler = shutil.which('swiftc')
    if not compiler:
        if args.require_swift:
            raise SystemExit('Swift compiler required for the remote recommendations fixture')
        print('SKIP: Swift compiler unavailable; macOS CI runs this check with --require-swift')
    else:
        (tmp / 'Stubs.swift').write_text(STUBS)
        (tmp / 'Extras.swift').write_text(EXTRAS)
        (tmp / 'main.swift').write_text(MAIN)
        (tmp / 'work').mkdir()
        binary = tmp / 'bcd-remote-recs-check'
        built = subprocess.run([compiler] + [str(APP / n) for n in ('GameRecommendations.swift', 'GameRecommendationsList.swift',
                                                                    'GameRecommendationsSource.swift')]
                               + [str(tmp / n) for n in ('Stubs.swift', 'Extras.swift', 'main.swift')]
                               + ['-o', str(binary)], capture_output=True, text=True)
        check('the fixture compiles', built.returncode == 0,
              built.stderr[-4000:])
        if built.returncode == 0:
            env = dict(os.environ, BCD_RECS_JSON=str(JSON_PATH), BCD_RECS_WORK=str(tmp / 'work'))
            run = subprocess.run([str(binary)], capture_output=True, text=True, env=env, timeout=600)
            print(run.stdout.strip())
            if run.stderr.strip():
                print(run.stderr.strip()[-2000:])
            check('the Swift fixture passes', run.returncode == 0)

if failures:
    print(f'check-remote-recommendations: {len(failures)} FAILED')
    raise SystemExit(1)
print('check-remote-recommendations: all passed')
