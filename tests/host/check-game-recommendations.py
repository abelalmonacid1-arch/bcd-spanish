#!/usr/bin/env python3
# Portions copyright 2026 Russell Barton: code taken from https://github.com/thebcd69/bcd-games (pull request #46 by rbarton124)
# under GPL-3.0-or-later with the Madeira Converter Exception and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""BCD's built-in recommended settings per game (recommended/recommendations.json).

The data: rule ids are unique, no key is set twice for the same build, and every key that is not env.NAME is one the settings
catalog knows.

The Swift fixture compiles the real GameRecommendations*.swift and GameRecommendationsApply.swift against small stand-ins for
the app types and runs them: how games are recognised, the first-sight, update and reset rules, and that a newer list reaches
untouched configs and never a changed one.
"""
from pathlib import Path
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--require-swift', action='store_true')
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
app = root / 'app/Madeira'
files = (app / 'GameFiles.swift').read_text()
profiles = (app / 'GameProfiles.swift').read_text()
recs_path = root / 'recommended/recommendations.json'
rules = json.loads(recs_path.read_text())['rules']
catalog_keys = set(re.findall(r'ConfigOption\(key: "([^"]+)"', (app / 'ConfigCatalog.generated.swift').read_text()))


def block(source, start, end):
    i = source.index(start)
    return source[i:source.index(end, i) + len(end)]


def settings(lines):
    """(key, first build, last build) of each line that is not a comment."""
    for line in lines:
        text, first, last = (line, 0, 10 ** 9) if isinstance(line, str) else \
            (line['line'], line.get('minBuild', 0), line.get('maxBuild', 10 ** 9))
        if text.strip() and not text.lstrip().startswith('#'):
            yield text.split('=', 1)[0].strip(), first, last


assert len({r['id'] for r in rules}) == len(rules), 'a rule id is used twice'
for r in rules:
    for part in ('config', 'smallRAMConfig'):
        seen = {}
        for key, first, last in settings(r.get(part, [])):
            assert key.startswith('env.') or key in catalog_keys, (r['id'], 'not a key BCD reads', key)
            assert all(last < a or first > b for a, b in seen.get(key, [])), (r['id'], 'a key twice for the same build', key)
            seen.setdefault(key, []).append((first, last))
print('PASS: rule ids are unique, no key twice for a build, every non-env key is in the settings catalog')

# The Swift fixture: the real files with small stand-ins for the app types they use.
stable_hash = block(files, '    static func stableHash(_ s: String) -> UInt64 {', '\n    }\n')
profile_text = block(profiles, '    var text: String {', '\n    }\n')
profile_parse = block(profiles, '    static func parse(_ text: String) -> [String: String] {', '\n    }\n')
stubs = r'''import Foundation

enum CoverStore {
''' + stable_hash + r'''}

enum DisplayMode: String { case fit, fill, stretch, aspect }

enum ResolutionChoices { static var screen720Value: String? { "1568x720" } }   // a 19.5:9 iPhone

final class LibraryModel {
    static let shared = LibraryModel()
    var entries: [LibraryEntry] = []
    func save(_ entry: LibraryEntry) {
        if let i = entries.firstIndex(where: { $0.windowsPath == entry.windowsPath }) { entries[i] = entry } else { entries.append(entry) }
    }
    static var drive: URL { URL(fileURLWithPath: ProcessInfo.processInfo.environment["MADEIRA_TEST_DRIVE"]!, isDirectory: true) }
}

final class LogStore {
    static let shared = LogStore()
    enum Level { case info, error }
    var lines: [String] = []
    func log(_ message: String, level: Level = .info) { lines.append(message) }
}

struct LibraryEntry {
    var title: String
    var windowsPath: String
    var steamAppID: Int? = nil
    var desktop: Bool? = nil
    var config: String? = nil
    var resolution = "1408x648"
    var display: String? = nil
    var fpsMode = 1
    var fastSync: Bool? = nil
    var semaphoreFastPath: Bool? = nil
}

final class PrefStore {
    static let shared = PrefStore()
    var flags: [String: Bool] = [:]
    var screens: [String: String] = [:]
}

enum LibraryPrefs {
    static let screenSizes = ["", "1280x720", "fill", "fill-mfx15", "1600x900", "1920x1080"]
    static func avx(_ path: String) -> Bool { PrefStore.shared.flags["avx|" + path] ?? false }
    static func setAVX(_ on: Bool, for path: String) { PrefStore.shared.flags["avx|" + path] = on ? true : nil }
    static func nvidia(_ path: String) -> Bool { PrefStore.shared.flags["nvidia|" + path] ?? false }
    static func setNvidia(_ on: Bool, for path: String) { PrefStore.shared.flags["nvidia|" + path] = on ? true : nil }
    static func wineVCRT(_ path: String) -> Bool { PrefStore.shared.flags["vcrt|" + path] ?? false }
    static func setWineVCRT(_ on: Bool, for path: String) { PrefStore.shared.flags["vcrt|" + path] = on ? true : nil }
    static func safeSync(_ path: String) -> Bool { PrefStore.shared.flags["safe|" + path] ?? false }
    static func setSafeSync(_ on: Bool, for path: String) { PrefStore.shared.flags["safe|" + path] = on ? true : nil }
    static func screen(_ path: String) -> String { PrefStore.shared.screens[path] ?? "" }
    static func setScreen(_ size: String, for path: String) { PrefStore.shared.screens[path] = size.isEmpty ? nil : size }
}

struct GameProfile {
    let windowsPath: String
    var url: URL? {
        URL(fileURLWithPath: ProcessInfo.processInfo.environment["MADEIRA_TEST_CONFIGS"]!, isDirectory: true)
            .appendingPathComponent(String(format: "%016llx.cfg", CoverStore.stableHash(windowsPath.lowercased())))
    }
''' + profile_text + profile_parse + '}\n'

main = r'''import Foundation

func check(_ ok: Bool, _ what: String, line: Int = #line) {
    if !ok { print("FAILED (main.swift line \(line)): \(what)"); exit(1) }
}

let R = GameRecommendations.self
let steam = #"C:\Program Files (x86)\Steam\steamapps\common"#

// The lists: the repository's recommended/recommendations.json, the app's bundle resource, read as
// the app reads it (RecommendationsStore.initialList); no download is kept here.
RecommendationsStore.builtInURL = URL(fileURLWithPath: ProcessInfo.processInfo.environment["BCD_TEST_RECOMMENDATIONS"]!)
RecommendationsStore.directory = URL(fileURLWithPath: ProcessInfo.processInfo.environment["BCD_TEST_RECS_DIR"]!, isDirectory: true)
RecommendationsStore.build = 602
check(R.active.origin == .builtIn && R.all.count == @RULE_COUNT@ && R.standard?.id == "standard", "the built-in list")
let turingAt726 = RecommendationsStore.builtInFile()?.list(build: 726, origin: .builtIn)
let turingAt725 = RecommendationsStore.builtInFile()?.list(build: 725, origin: .builtIn)
let turingInstall = steam + #"\Turing Complete"#
check(turingAt726?.match(windowsPath: turingInstall, steamAppID: 1444480, fileExists: { _ in true })?.id == "turing-complete"
      && turingAt725?.match(windowsPath: turingInstall, steamAppID: 1444480, fileExists: { _ in true }) == nil
      && turingAt726?.match(windowsPath: "Turing Complete.exe", steamAppID: nil, fileExists: { _ in true }) == nil,
      "Turing Complete's executable page recheck is scoped to its Steam entry on the first build that ships it")
// Upstream port 2026-10-25 (build 602): The Adventures of Elliot's rule and lines are for this build and later; an older build reads the list without the rule.
check(RecommendationsStore.builtInFile()?.list(build: 601, origin: .builtIn).rules.contains { $0.recommendation.id == "the-adventures-of-elliot" } == false
      && RecommendationsStore.builtInFile()?.list(build: 602, origin: .builtIn).rules.contains { $0.recommendation.id == "the-adventures-of-elliot" } == true
      && RecommendationsStore.builtInFile()?.list(build: 601, origin: .builtIn).rules.count == @RULE_COUNT@ - 1,
      "the Elliot rule is dropped by build 601 and kept from 602")
// Night round 2026-11-11 (T1, "[build] v0.1.634 (634.4)"): a re-signed copy's CFBundleVersion "634.4" reads as build 634, not "unknown".
check(RecommendationsStore.buildNumber("634") == 634 && RecommendationsStore.buildNumber("634.4") == 634
      && RecommendationsStore.buildNumber("x") == nil && RecommendationsStore.buildNumber("") == nil,
      "CFBundleVersion 634 and 634.4 are build 634; text is no build")

extension GameRecommendations {
    static func rule(_ id: String) -> GameRecommendation { all.first { $0.id == id }! }
    static var rdr2Steam: GameRecommendation { rule("rdr2-steam") }
    static var gta5EnhancedSteam: GameRecommendation { rule("gta5e-steam") }
    static var gta5EnhancedOther: GameRecommendation { rule("gta5e-other") }
    static var gta5LegacySteam: GameRecommendation { rule("gta5l-steam") }
    static var gta5LegacyOther: GameRecommendation { rule("gta5l-other") }
    static var ghostOfTsushima: GameRecommendation { rule("ghost-of-tsushima") }
    static var godOfWar: GameRecommendation { rule("god-of-war") }
}

func id(_ path: String, _ app: Int? = nil, files: [String] = []) -> String {
    let have = Set(files.map { $0.lowercased() })
    return R.match(windowsPath: path, steamAppID: app, fileExists: { have.contains($0.lowercased()) })?.id ?? "none"
}

// How a game is recognised.
let rdr2 = steam + #"\Red Dead Redemption 2"#
check(id(rdr2, 1174180) == "rdr2-steam", "RDR2 by its App ID")
check(id(rdr2) == "rdr2-steam", "RDR2 by its Steam folder")
check(id("D:\\SteamLibrary\\steamapps\\common\\Red Dead Redemption 2\\") == "rdr2-steam", "another Steam library, trailing backslash")
check(id(#"C:\Games\Red Dead Redemption 2\RDR2.exe"#) == "rdr2-other" && id(#"C:\Games\Red Dead Redemption 2\PlayRDR2.exe"#) == "rdr2-other"
      && id(#"C:\Games\Red Dead Redemption 2\RDR2Launcher.exe"#) == "rdr2-other",
      "RDR2 outside Steam: the other copy's list")
check(id(rdr2 + #"\RDR2.exe"#) == "rdr2-steam" && id(rdr2 + #"\PlayRDR2.exe"#) == "rdr2-steam", "RDR2's programs inside Steam")
check(id(rdr2 + #"\Redistributables\vc_redist.x64.exe"#) == "none", "a redistributable in a game's Steam folder")
check(id(rdr2 + #"\start.bat"#) == "none" && id(steam + #"\Grand Theft Auto V Enhanced\launch.cmd"#) == "none",
      "a batch file inside a Steam game's folder")
let gta = steam + #"\Grand Theft Auto V Enhanced"#
check(id(gta, 3240220) == "gta5e-steam", "GTA V Enhanced by its App ID")
check(id(gta) == "gta5e-steam", "GTA V Enhanced by its Steam folder")
check(id(gta + #"\PlayGTAV.exe"#, files: [gta + #"\GTA5_Enhanced.exe"#]) == "gta5e-steam", "PlayGTAV.exe inside Steam is the Steam copy")
let renamed = steam + #"\GTAV Enhanced Copy"#
check(id(renamed + #"\PlayGTAV.exe"#, files: [renamed + #"\GTA5_Enhanced.exe"#]) == "gta5e-steam", "in any Steam library folder")
check(id(gta + #"\_CommonRedist\vc_redist.x64.exe"#, files: [gta + #"\GTA5_Enhanced.exe"#]) == "none", "not its redistributables")
let other = #"C:\Games\GTA V Enhanced"#
check(id(other + #"\PlayGTAV.exe"#, files: [other + #"\GTA5_Enhanced.exe"#]) == "gta5e-other", "PlayGTAV.exe elsewhere")
check(id(other + #"\GTA5_Enhanced.exe"#, files: [other + #"\GTA5_Enhanced.exe"#]) == "gta5e-other", "GTA5_Enhanced.exe elsewhere")
check(id(#"C:\GAMES\gta v enhanced\PLAYGTAV.EXE"#, files: [other + #"\gta5_enhanced.exe"#]) == "gta5e-other", "names in any case")
check(id("C:/Games/GTA V Enhanced/PlayGTAV.exe", files: [other + #"\GTA5_Enhanced.exe"#]) == "gta5e-other", "forward slashes")
check(id(#"C:\Games\GTA V\PlayGTAV.exe"#, files: [#"C:\Games\GTA V\GTA5.exe"#]) == "gta5l-other", "the legacy edition outside Steam: its own list")
check(id(#"C:\Program Files\Epic Games\GTAV\PlayGTAV.exe"#, files: [#"C:\Program Files\Epic Games\GTAV\GTA5.exe"#]) == "gta5l-other",
      "the Epic copy's PlayGTAV.exe")
check(id(#"C:\Games\GTA V\GTA5.exe"#) == "gta5l-other", "GTA5.exe outside Steam: the legacy list")
check(id(#"C:\Games\GTA V\PlayGTAV.exe"#) == "none", "PlayGTAV.exe outside Steam with neither game program beside it")
let legacy = steam + #"\Grand Theft Auto V"#
check(id(legacy, 271590) == "gta5l-steam", "GTA V Legacy by its App ID")
check(id(legacy) == "gta5l-steam", "GTA V Legacy by its Steam folder")
check(id(legacy + #"\PlayGTAV.exe"#, files: [legacy + #"\GTA5.exe"#]) == "gta5l-steam", "Legacy's PlayGTAV.exe inside Steam")
check(id(legacy + #"\GTA5.exe"#) == "gta5l-steam", "Legacy's GTA5.exe inside Steam")
check(id(legacy + #"\PlayGTAV.exe"#) == "none", "PlayGTAV.exe inside Steam with neither game program beside it")
check(id(gta + #"\PlayGTAV.exe"#, files: [gta + #"\GTA5_Enhanced.exe"#, gta + #"\GTA5.exe"#]) == "gta5e-steam",
      "GTA5_Enhanced.exe beside PlayGTAV.exe stays Enhanced, even with a GTA5.exe there")
check(id(legacy + #"\_CommonRedist\vc_redist.x64.exe"#, 271590) == "none", "not Legacy's redistributables")
// Round 668 N110 (owner 2026-11-17): a rule that names only programs (no App ID, no Steam folder) reaches a library Steam
// start by one of its programs in the install folder; its Steam flag and beside files count; App IDs and folders come first.
func idIn(_ folder: String, _ app: Int?, programs: [String], files: [String] = []) -> String {
    let have = Set(files.map { $0.lowercased() })
    return R.match(windowsPath: folder, steamAppID: app, fileExists: { have.contains($0.lowercased()) },
                   programsIn: { $0.lowercased() == folder.lowercased() ? programs : [] })?.id ?? "none"
}
let outlast = steam + #"\Outlast 2"#
check(idIn(outlast, 414700, programs: [outlast + #"\Binaries\Win64\Outlast2.exe"#]) == "outlast-2"
      && idIn(outlast, nil, programs: [outlast + #"\OUTLAST2.EXE"#]) == "outlast-2",
      "N110: a programs-only rule by its program in the Steam folder (by App ID, or by the folder under steamapps\\common)")
check(id(outlast, 414700) == "none" && idIn(outlast, 414700, programs: []) == "none",
      "N110: without the folder's programs (no scan, or none found) nothing, as before")
check(idIn(#"C:\Games\Outlast 2"#, nil, programs: [#"C:\Games\Outlast 2\Outlast2.exe"#]) == "none",
      "N110: a folder that is not a Steam start is not scanned")
let fo4 = steam + #"\Fallout 4 Copy"#
check(idIn(fo4, 999_999, programs: [fo4 + #"\Fallout4.exe"#]) == "none",
      "N110: a program marked as the non-Steam copy's (fallout-4-other) is not taken for a Steam start")
let nwjs = steam + #"\Some NW Game"#
check(idIn(nwjs, 999_998, programs: [nwjs + #"\Game.exe"#], files: [nwjs + #"\nw.dll"#]) == "nwjs-game-exe"
      && idIn(nwjs, 999_998, programs: [nwjs + #"\Game.exe"#]) == "none",
      "N110: a program's beside file counts in the program's own folder")
check(idIn(steam + #"\Other"#, 1, programs: [steam + #"\Other\enshrouded.exe"#]) == "none",
      "N110: a rule with App IDs or Steam folders is not reached by its program in another game's folder")
check(idIn(rdr2, 1_174_180, programs: [outlast + #"\Outlast2.exe"#]) == "rdr2-steam",
      "N110: an App ID match comes before the programs")
do {   // N110: drivePrograms reads the install folder in drive_c (four levels, not data or redistributable folders)
    let folder = #"C:\Steam\steamapps\common\Outlast 2"#
    let base = LibraryModel.drive.appendingPathComponent("Steam/steamapps/common/Outlast 2", isDirectory: true)
    for rel in ["Binaries/Win64/Outlast2.exe", "OutlastLauncher.exe", "_CommonRedist/vcredist/vc_redist.x64.exe",
                "Outlast2_Data/Plugins/helper.exe", "A/B/C/three.exe", "A/B/C/D/deep.exe", "readme.txt"] {
        let url = base.appendingPathComponent(rel)
        try! FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        FileManager.default.createFile(atPath: url.path, contents: Data())
    }
    let found = Set(GameRecommendations.drivePrograms(folder).map { $0.lowercased() })
    let want = Set([folder + #"\Binaries\Win64\Outlast2.exe"#, folder + #"\OutlastLauncher.exe"#, folder + #"\A\B\C\three.exe"#].map { $0.lowercased() })
    check(found == want, "N110: drivePrograms finds the programs four levels deep and skips data and redistributable folders: \(found)")
    check(GameRecommendations.drivePrograms(folder + #"\"#).count == 3, "N110: a trailing backslash names the same folder")
    check(GameRecommendations.recommendation(windowsPath: folder, steamAppID: 414_700)?.id == "outlast-2",
          "N110: a library start of the Steam copy gets the programs-only rule")
    check(GameRecommendations.drivePrograms(#"C:\Steam\steamapps\common\Missing"#).isEmpty
          && GameRecommendations.drivePrograms(#"D:\Games\Outlast 2"#).isEmpty, "N110: a missing folder, or one off C:, gives nothing")
}
// The device's RAM: GTA V Legacy's 3 GB RAM swap only under 12 GB; a 12 GB phone and a 16 GB iPad get the same lists.
R.deviceRAMBytes = 11_695 << 20
let onTwelve = R.all.map { $0.fileText }
check(!R.gta5LegacySteam.fileText.contains("swap-mb") && !R.gta5LegacySteam.fileText.contains("vram-mb"),
      "a 12 GB phone: no RAM swap in GTA V Legacy's list")
R.deviceRAMBytes = 16 << 30
check(R.all.map { $0.fileText } == onTwelve, "a 16 GB iPad: the same lists as a 12 GB phone")
R.deviceRAMBytes = 7_500 << 20
// v6 (round 631): of the round's lines after tbs, the harness's build (602) gets only the TLS line (minBuild 580)
check(R.gta5LegacySteam.fileText.hasSuffix("env.MADEIRA_METAL_HUD_MAIN = 1\nenv.MADEIRA_OPTIN_DLLS = tbs\nenv.MADEIRA_TLS_CLEAR_OWN_PROCESS = 1\nswap-mb = 3072\n"),
      "an 8 GB phone: the 3 GB RAM swap after GTA V Legacy's list (v5: + the launcher's tbs, round 630; v6: round 631)")
check(R.gta5LegacyOther.fileText.hasSuffix("env.MADEIRA_STEAM_IDENTITY = none\nenv.BCD_EPIC_HOST_START = 1\nenv.MADEIRA_OPTIN_DLLS = tbs\nenv.MADEIRA_TLS_CLEAR_OWN_PROCESS = 1\nswap-mb = 3072\n"),
      "an 8 GB phone: the same 3 GB RAM swap after the non-Steam Legacy list (v3: + the Epic host start, v4: + the launcher's tbs, round 630; v5: round 631)")
R.deviceRAMBytes = 11_695 << 20
check(id(other + #"\PlayGTAV.exe"#) == "none", "PlayGTAV.exe without GTA5_Enhanced.exe beside it")
check(id(#"C:\GhostOfTsushima\GhostOfTsushima.exe"#) == "ghost-of-tsushima", "GoT by its program")
check(id(#"E:\Some Other Folder\ghostoftsushima.EXE"#) == "ghost-of-tsushima", "GoT anywhere, in any case")
check(id(steam + #"\Ghost of Tsushima DIRECTOR'S CUT"#, 2215430) == "ghost-of-tsushima", "GoT from Steam")
check(id(steam + #"\Ghost of Tsushima DIRECTOR'S CUT"#) == "ghost-of-tsushima", "GoT by its Steam folder")
check(id(steam + #"\GodOfWar"#) == "god-of-war" && id("D:\\SteamLibrary\\steamapps\\common\\God of War") == "god-of-war",
      "GoW by its Steam folder")
check(id(steam + #"\Horizon Zero Dawn"#) == "horizon-zero-dawn", "Horizon Zero Dawn by its Steam folder")
check(id(steam + #"\Horizon Zero Dawn Remastered"#, 2561580) != "horizon-zero-dawn", "the remaster is not the original: the original's lines never reach it")
check(id(steam + #"\Ghost"#, 1, files: [steam + #"\Ghost\GhostOfTsushima.exe"#]) == "none", "a library Steam game is its App ID or folder name")
check(id(#"C:\God of War\GoW.exe"#) == "god-of-war", "GoW by its program")
check(id(steam + #"\God of War"#, 1593500) == "god-of-war", "GoW from Steam")
check(id(#"C:\Games\God of War Ragnarok\GoWR.exe"#) == "none", "Ragnarok is another game")
check(id(#"C:\Horizon - Zero Down CE\HorizonZeroDawn.exe"#) == "horizon-zero-dawn", "Horizon Zero Dawn by its program (GOG)")
check(id(steam + #"\Horizon Zero Dawn\HorizonZeroDawn.exe"#) == "horizon-zero-dawn", "its program inside Steam")
check(id(steam + #"\Horizon Zero Dawn"#, 1151640) == "horizon-zero-dawn", "Horizon Zero Dawn from Steam")
check(id(#"C:\Games\Horizon Zero Dawn Remastered\HorizonZeroDawnRemastered.exe"#) == "none", "the remaster is another game")
let hfw = steam + #"\Horizon Forbidden West Complete Edition"#
check(id(hfw, 2420110) == "horizon-forbidden-west", "Horizon Forbidden West by its App ID")
check(id(hfw) == "horizon-forbidden-west", "Horizon Forbidden West by its Steam folder")
check(id(hfw + #"\HorizonForbiddenWest.exe"#) == "horizon-forbidden-west", "its program inside Steam")
check(id(#"D:\Games\HFW\horizonforbiddenwest.EXE"#) == "horizon-forbidden-west", "its program anywhere, in any case")
check(id(hfw + #"\crs-handler.exe"#) == "none", "not its crash reporter")
let crysis = steam + #"\Crysis Remastered"#
check(id(crysis, 1715130) == "crysis-remastered", "Crysis Remastered by its App ID")
check(id(crysis) == "crysis-remastered", "Crysis Remastered by its Steam folder")
check(id(crysis + #"\Bin64\CrysisRemastered.exe"#) == "crysis-remastered", "its program inside Steam")
check(id(#"C:\Games\Crysis\Bin64\Crysis.exe"#) == "none", "the original Crysis is another game")
let crysis2 = steam + #"\Crysis 2 Remastered"#, crysis3 = steam + #"\Crysis 3 Remastered"#
check(id(crysis2, 2096600) == "crysis-2-remastered" && id(crysis3, 2096610) == "crysis-3-remastered", "Crysis 2 and 3 Remastered by their App IDs")
check(id(crysis2) == "crysis-2-remastered" && id(crysis3) == "crysis-3-remastered", "by their Steam folders")
check(id(crysis2 + #"\Bin64\Crysis2Remastered.exe"#) == "crysis-2-remastered"
      && id(crysis3 + #"\Bin64\Crysis3Remastered.exe"#) == "crysis-3-remastered", "their programs inside Steam")
check(id(#"C:\Games\Crysis 2\Bin32\Crysis2.exe"#) == "none", "the original Crysis 2 is another game")
let rca = steam + #"\Ratchet & Clank - Rift Apart"#
check(id(rca, 1895880) == "ratchet-clank-rift-apart", "Rift Apart by its App ID")
check(id(rca) == "ratchet-clank-rift-apart", "Rift Apart by its Steam folder")
check(id(rca + #"\RiftApart.exe"#) == "ratchet-clank-rift-apart", "its program inside Steam")
check(id(#"D:\Games\RC\RIFTAPART.exe"#) == "ratchet-clank-rift-apart", "its program anywhere, in any case")
let msfs = steam + #"\MSFS2024"#
check(id(msfs, 2537590) == "msfs-2024", "MSFS 2024 by its App ID")
check(id(msfs) == "msfs-2024", "MSFS 2024 by its Steam folder")
check(id(msfs + #"\FlightSimulator2024.exe"#) == "msfs-2024", "its program inside Steam")
check(id(#"C:\Games\MSFS2024\FlightSimulator.exe"#) == "none", "Flight Simulator 2020's program is another game")
let milesm = steam + #"\Marvel's Spider-Man Miles Morales"#
check(id(milesm, 1817190) == "marvels-spider-man-miles-morales", "Miles Morales by its App ID")
check(id(milesm) == "marvels-spider-man-miles-morales", "Miles Morales by its Steam folder")
check(id(milesm + #"\MilesMorales.exe"#) == "marvels-spider-man-miles-morales", "its program inside Steam")
check(id(steam + #"\Marvel's Spider-Man Remastered"#, 1817070) == "marvels-spider-man-remastered", "Spider-Man Remastered has its own list (build 580), not Miles Morales'")
// Build 580's lists (tur580): each by App ID, by Steam folder and by its program inside Steam; the same program outside Steam is nobody's
// (no copy gets a list), and the original of a remaster keeps its own.
let list580: [(String, Int, String, String?)] = [
    ("BlazblueEntropyEffect", 2273430, "blazblue-entropy-effect", "BlazblueEntropyEffect.exe"),
    ("DARK SOULS III", 374320, "dark-souls-iii", #"Game\DarkSoulsIII.exe"#),
    ("Raidou TMOTSA", 2288350, "raidou-remastered", "Raidou TMOTSA.exe"),
    ("Yakuza Like a Dragon", 1235140, "yakuza-like-a-dragon", #"runtime\media\YakuzaLikeADragon.exe"#),
    ("Batman Arkham City GOTY", 200260, "batman-arkham-city-goty", #"Binaries\Win32\BatmanAC.exe"#),
    ("MGS_PW", 2492660, "metal-gear-solid-peace-walker", nil),
    ("LMSR", 2545360, "lonely-mountains-snow-riders", "LMSR_Windows64_Steam.exe"),
    ("Trails in the Sky 1st Chapter", 3375780, "trails-in-the-sky-1st-chapter", "sora_1st.exe"),
    ("Subnautica2", 1962700, "subnautica-2", #"Subnautica2\Binaries\Win64\Subnautica2-Win64-Shipping.exe"#),
    ("Red Dead Redemption", 2668510, "rdr1-steam", "PlayRDR.exe"),
]
for (folder, app, rule, exe) in list580 {
    check(id(steam + "\\" + folder, app) == rule, "\(rule) by its App ID")
    check(id(steam + "\\" + folder) == rule, "\(rule) by its Steam folder")
    if let exe {
        check(id(steam + "\\" + folder + "\\" + exe) == rule, "\(rule): its program inside Steam")
        // Round 623: Trails in the Sky's v2 also matches a program-folder start (M5G99X); every other list stays Steam-only.
        // Round 624 (owner: where a copy came from does not matter): Dark Souls III and the two Resident Evil lists too.
        // Round 624 (D2 S5): every list of this batch whose lines say nothing about Steam; the Dock-key and twin lists (rdr1-steam ...) stay Steam-only.
        let outside = ["trails-in-the-sky-1st-chapter", "dark-souls-iii", "resident-evil-6", "resident-evil-revelations-2", "blazblue-entropy-effect",
                       "raidou-remastered", "yakuza-like-a-dragon", "batman-arkham-city-goty", "lonely-mountains-snow-riders", "subnautica-2",
                       "resident-evil-requiem", "resident-evil-requiem-demo"].contains(rule) ? rule : "none"
        check(id(#"D:\Games\Copy\"# + (exe.split(separator: "\\").last.map(String.init) ?? exe)) == outside, "\(rule): the same program outside Steam gets \(outside == "none" ? "no list" : "its list")")
    }
}
// Arkham City v2 (2026-10-23, Send Log TPKM8C): its launcher started from the library takes the game's list when BatmanAC.exe is beside it;
// Arkham Asylum's BmLauncher.exe (no BatmanAC.exe beside it) does not.
let acBin = steam + #"\Batman Arkham City GOTY\Binaries\Win32"#
check(id(acBin + #"\BmLauncher.exe"#, files: [acBin + #"\BatmanAC.exe"#]) == "batman-arkham-city-goty", "Arkham City's BmLauncher.exe beside BatmanAC.exe")
check(id(steam + #"\Batman Arkham Asylum GOTY\Binaries\BmLauncher.exe"#) != "batman-arkham-city-goty", "Arkham Asylum's BmLauncher.exe is not Arkham City")
check(id(#"D:\Games\Copy\BmLauncher.exe"#, files: [#"D:\Games\Copy\BatmanAC.exe"#]) == "batman-arkham-city-goty",
      "round 624: the launcher outside Steam takes the game's list too when BatmanAC.exe is beside it")
check(id(#"D:\Games\Copy\BmLauncher.exe"#) == "none", "the launcher anywhere without BatmanAC.exe beside it gets no list")
// Build 591's lists (tur591): the same recognition, for the games that fail today.
let list591: [(String, Int, String, String?)] = [
    ("RESIDENT EVIL requiem BIOHAZARD requiem", 3764200, "resident-evil-requiem", "re9.exe"),
    ("LIS - Remastered", 1265920, "life-is-strange-remastered", #"LIS\Binaries\Win64\LiS-Win64-Shipping.exe"#),
    ("Life is Strange 2", 532210, "life-is-strange-2", #"LIS2\Binaries\Win64\LIS2-Win64-Shipping.exe"#),
    ("ProjectZomboid", 108600, "project-zomboid", "ProjectZomboid64.exe"),
    ("SpiderHeck", 1329500, "spiderheck", "SpiderHeckApp.exe"),
    ("ROUNDS", 1557740, "rounds", "ROUNDS.exe"),
    ("PlateUp", 1599600, "plateup", #"PlateUp\PlateUp.exe"#),
    ("FINAL FANTASY TACTICS - The Ivalice Chronicles", 1004640, "final-fantasy-tactics-ivalice-chronicles", "FFT_enhanced.exe"),
    ("Age2HD", 221380, "age-of-empires-ii-hd", nil),
    ("Fallout New Vegas", 22380, "fallout-new-vegas", "FalloutNVLauncher.exe"),
    ("Digimon Story Cyber Sleuth Complete Edition", 1042550, "digimon-story-cyber-sleuth", #"app_digister\Digimon Story CS.exe"#),
    ("FINAL FANTASY XV PLAYABLE DEMO", 671210, "final-fantasy-xv-demo", "ffxv_s.exe"),
    ("Borderlands 3", 397540, "borderlands-3", #"OakGame\Binaries\Win64\Borderlands3.exe"#),
    ("Zenless Zone Zero", 4162040, "zenless-zone-zero", "HYP.exe"),
    ("JetboardJoust", 1181600, "jetboard-joust", "JetboardJoust.exe"),
]
// 2026-10-23: Darksiders II Deathinitive Edition (64-bit Direct3D 9), build 595.
let list595: [(String, Int, String, String?)] = [
    ("Darksiders II Deathinitive Edition", 388410, "darksiders-ii-deathinitive", "Darksiders2.exe"),
]
for (folder, app, rule, exe) in list595 {
    check(id(steam + "\\" + folder, app) == rule, "\(rule) by its App ID")
    check(id(steam + "\\" + folder) == rule, "\(rule) by its Steam folder")
    if let exe {
        check(id(steam + "\\" + folder + "\\" + exe) == rule, "\(rule): its program inside Steam")
        check(id(#"D:\Games\Copy\"# + exe) == rule, "\(rule): its program's name matches wherever it is installed")
    }
}
// 2026-10-24: Sekiro (code page 932), MudRunner and Indivisible (64-bit Direct3D 9), build 598; and (ajan22) Risk of Rain 2, Stardew Valley and Counter-Strike: Source (by App ID, Steam folder and program name, inside Steam or not).
let list598: [(String, Int, String, String?)] = [
    ("Sekiro", 814380, "sekiro-shadows-die-twice", "sekiro.exe"),
    ("MudRunner", 675010, "mudrunner", "MudRunner.exe"),
    ("Indivisible", 421170, "indivisible", "Indivisible.exe"),
    ("Terraria", 105600, "terraria", "Terraria.exe"),
    ("Risk of Rain 2", 632360, "risk-of-rain-2", "Risk of Rain 2.exe"),
    ("Stardew Valley", 413150, "stardew-valley", "Stardew Valley.exe"),
    ("Counter-Strike Source", 240, "counter-strike-source", "cstrike_win64.exe"),
    ("Lego Batman", 21000, "lego-batman-the-videogame", "LEGOBatman.exe"),
    ("Silent Hunter 3", 15210, "silent-hunter-3", nil),
    ("Just Cause 3", 225540, "just-cause-3", "JustCause3.exe"),
]
for (folder, app, rule, exe) in list598 {
    check(id(steam + "\\" + folder, app) == rule, "\(rule) by its App ID")
    check(id(steam + "\\" + folder) == rule, "\(rule) by its Steam folder")
    if let exe {
        check(id(steam + "\\" + folder + "\\" + exe) == rule, "\(rule): its program inside Steam")
        check(id(#"D:\Games\Copy\"# + exe) == rule, "\(rule): its program's name matches wherever it is installed")
    }
}
// Upstream port 2026-10-25 (ajan45, build 602): The Adventures of Elliot, by its App ID, its Steam folder and its shipping program's name wherever it is installed. The
// launcher stub Elliot.exe is a generic name and takes nothing.
let elliotFolder = "The Adventures of Elliot The Millennium Tales"
check(id(steam + "\\" + elliotFolder, 3483510) == "the-adventures-of-elliot", "the-adventures-of-elliot by its App ID")
check(id(steam + "\\" + elliotFolder) == "the-adventures-of-elliot", "the-adventures-of-elliot by its Steam folder")
check(id(steam + "\\" + elliotFolder + #"\Elliot\Binaries\Win64\Elliot-Win64-Shipping.exe"#) == "the-adventures-of-elliot", "the-adventures-of-elliot: its program inside Steam")
check(id(#"D:\Games\Copy\Elliot-Win64-Shipping.exe"#) == "the-adventures-of-elliot", "the-adventures-of-elliot: its program's name matches wherever it is installed")
check(id(#"D:\Games\Copy\Elliot.exe"#) == "none" && id(steam + #"\The Adventures of Elliot Soundtrack"#, 3483511) == "none",
      "the launcher stub Elliot.exe and a neighbouring App ID take nothing")
check(id(steam + #"\Silent Hunter 3\sh3.exe"#) == "silent-hunter-3", "silent-hunter-3: its program inside Steam")
// 2026-10-24 (ajan26): Silent Hill 3 is also sh3.exe; Silent Hunter 3's list takes the program inside a Steam library only. LEGO Batman 2 is another game.
check(id(#"D:\Games\Silent Hill 3\sh3.exe"#) == "none" && id(steam + #"\Lego Batman 2"#, 213330) == "none" && id(#"D:\Games\Copy\LEGOBatman2.exe"#) == "none"
      && id(steam + #"\Just Cause 2"#, 8190) == "none", "Silent Hill 3 outside Steam, LEGO Batman 2 and Just Cause 2 do not take these lists")
check(id(steam + #"\Risk of Rain"#, 248820) == "none" && id(steam + #"\Stardew Valley Expanded"#) == "none", "the first Risk of Rain and a mod folder do not take these lists")
check(id(steam + #"\Counter-Strike Global Offensive"#, 730) != "counter-strike-source" && id(steam + #"\Half-Life 2"#, 220) == "half-life-2", "Counter-Strike 2 and Half-Life 2 do not take Counter-Strike: Source's list (Half-Life 2 has its own row, round 707)")
check(id(steam + #"\Spintires"#, 263280) == "none" && id(steam + #"\Indivisible Soundtrack"#, 1094140) == "none"
      && id(steam + #"\tModLoader"#, 1281930) == "none" && id(steam + #"\Terraria Dedicated Server"#) == "none",
      "Spintires, Indivisible's soundtrack, tModLoader and the Terraria server folder do not take MudRunner's, Indivisible's or Terraria's list")
check(id(steam + #"\Darksiders Warmastered Edition"#, 462780) == "darksiders-warmastered-edition" && id(steam + #"\Darksiders Genesis"#, 710920) == "none",
      "the other Darksiders games do not take Darksiders II's list (their Direct3D is another story); Warmastered has its own (round 630, G1 S9)")
// 2026-10-24: Need for Speed Most Wanted (speed.exe) and Underground 2 (SPEED2.EXE), build 598's report of a 32-bit program's crash. Non-Steam
// programs: recognised by the program's name, wherever it is installed and in any case; nothing else takes them.
for (program, rule) in [("speed.exe", "nfs-most-wanted"), ("Speed.exe", "nfs-most-wanted"), ("SPEED2.EXE", "nfs-underground-2")] {
    check(id(#"C:\games\Need for Speed Most Wanted\"# + program) == rule, "\(rule): \(program) wherever it is installed")
    check(id(#"D:\Copy\"# + program) == rule, "\(rule): \(program) on another drive")
}
check(id(#"C:\games\NFS\speed3.exe"#) == "none" && id(#"C:\games\NFS\nfsc.exe"#) == "none" && id(#"C:\games\NFS\speedrunner.exe"#) == "none",
      "other programs with a similar name take neither Need for Speed list")
// 2026-10-24 (ajan22): Chuchel and Botanicula (32-bit Adobe AIR programs): by their program's name wherever they are installed, and by their Steam folder.
for (folder, program, rule) in [("Chuchel", "Chuchel.exe", "chuchel"), ("Chuchel", "chuchel.exe", "chuchel"), ("Botanicula", "Botanicula.exe", "botanicula")] {
    check(id(#"C:\Program Files\Epic Games\X\"# + program) == rule, "\(rule): \(program) wherever it is installed")
    check(id(steam + "\\" + folder + "\\" + program) == rule, "\(rule): \(program) inside Steam")
}
check(id(steam + #"\Chuchel"#) == "chuchel" && id(steam + #"\Botanicula"#) == "botanicula", "the Steam folders take their lists")
check(id(#"C:\games\chuchel2.exe"#) == "none" && id(#"C:\games\botanicula_demo.exe"#) == "none", "other programs with a similar name take neither list")
for (folder, app, rule, exe) in list591 {
    check(id(steam + "\\" + folder, app) == rule, "\(rule) by its App ID")
    check(id(steam + "\\" + folder) == rule, "\(rule) by its Steam folder")
    if let exe {
        check(id(steam + "\\" + folder + "\\" + exe) == rule, "\(rule): its program inside Steam")
        // round 624 (owner: where a copy came from does not matter): these lists take their program wherever it is installed
        let anyCopy: Set<String> = ["dark-souls-iii", "resident-evil-6", "resident-evil-revelations-2",
            // round 624: the program matches without a Steam condition (nothing in their lines is about Steam)
            "blazblue-entropy-effect", "raidou-remastered", "yakuza-like-a-dragon", "subnautica-2", "resident-evil-requiem", "resident-evil-requiem-demo",
            "life-is-strange-remastered", "life-is-strange-2", "project-zomboid", "spiderheck", "rounds", "plateup", "final-fantasy-tactics-ivalice-chronicles",
            "digimon-story-cyber-sleuth", "final-fantasy-xv-demo", "borderlands-3", "jetboard-joust", "jackal", "f1-2020",
            "lonely-mountains-snow-riders", "batman-arkham-city-goty"]
        check(id(#"D:\Games\Copy\"# + (exe.split(separator: "\\").last.map(String.init) ?? exe)) == (anyCopy.contains(rule) ? rule : "none"),
              anyCopy.contains(rule) ? "\(rule): the same program outside Steam gets the list too (round 624)" : "\(rule): the same program outside Steam gets no list")
    }
}
// 2026-10-23 (owner): the Spider-Man games by their program's name, wherever they are installed, and by Steam's App ID and folder.
check(id(steam + #"\Marvel's Spider-Man Remastered"#, 1817070) == "marvels-spider-man-remastered" && id(steam + #"\Marvel's Spider-Man Remastered"#) == "marvels-spider-man-remastered"
      && id(steam + #"\Marvel's Spider-Man Remastered\Spider-Man.exe"#) == "marvels-spider-man-remastered" && id(#"D:\Games\SMR\Spider-Man.exe"#) == "marvels-spider-man-remastered",
      "Spider-Man Remastered by its App ID, its folder and its program's name, inside Steam or not")
check(id(steam + #"\Marvel's Spider-Man 2"#, 2651280) == "marvels-spider-man-2" && id(steam + #"\Marvel's Spider-Man 2"#) == "marvels-spider-man-2"
      && id(steam + #"\Marvel's Spider-Man 2\Spider-Man2.exe"#) == "marvels-spider-man-2" && id(#"D:\Games\SM2\Spider-Man2.exe"#) == "marvels-spider-man-2",
      "Spider-Man 2 by its App ID, its folder and its program's name, inside Steam or not")
check(id(steam + #"\Age2HD\Launcher.exe"#) == "none", "Launcher.exe is too generic a name: the Age of Empires II HD rule has no program")
check(id(#"C:\Sword and Fairy 3\PAL3.exe"#) == "sword-and-fairy-3" && id(#"D:\Games\PAL3\PAL3.exe"#) == "sword-and-fairy-3", "Sword and Fairy 3 by its program's name, wherever it is (no App ID: a local game)")
// Round 624 (agent A, seven logs): Fallout 3 has its own list now (New Vegas's lines); New Vegas's list still is not Fallout 3's.
check(id(steam + #"\Fallout 3 goty"#) == "fallout-3" && id(steam + #"\Fallout 3 goty"#, 22370) == "fallout-3" && id(#"D:\Games\Fallout 3\Fallout3.exe"#) == "fallout-3"
      && id(steam + #"\Fallout New Vegas"#, 22380) == "fallout-new-vegas", "Fallout 3 by its App ID, folder and program; Fallout: New Vegas' list is not Fallout 3's")
// 2026-10-24 (ajan28): Fallout 4 has its own list, from Steam's copy only (App ID, folder, the launcher and the game); a copy outside Steam keeps the standard list.
check(id(steam + #"\Fallout 4"#, 377160) == "fallout-4" && id(steam + #"\Fallout 4"#) == "fallout-4" && id(steam + #"\Fallout 4\Fallout4Launcher.exe"#) == "fallout-4"
      && id(steam + #"\Fallout 4\Fallout4.exe"#) == "fallout-4" && id(steam + #"\Fallout New Vegas"#, 22380) != "fallout-4",
      "Fallout 4 by its App ID, its folder and its two programs inside Steam; New Vegas is not Fallout 4")
check(id(#"C:\Fallout 4\Fallout4.exe"#) == "fallout-4-other" && id(#"D:\Games\Fallout 4\Fallout4Launcher.exe"#) == "fallout-4-other",
      "a Fallout 4 copy outside Steam gets its own list: the voice line, not the launcher swap (its launcher is how a player enables mods there)")
check(id(#"D:\Games\Skyrim\SkyrimSE.exe"#) == "skyrim-special-edition-other" && id(#"D:\Games\Skyrim\SkyrimSELauncher.exe"#) == "skyrim-special-edition-other"
      && id(steam + #"\Skyrim Special Edition\SkyrimSE.exe"#) == "skyrim-special-edition", "Skyrim SE: the Steam copy its list, another copy the voice line alone")
check(id(steam + #"\Red Dead Redemption 2"#, 1174180) == "rdr2-steam" && id(steam + #"\Red Dead Redemption 2"#) == "rdr2-steam", "RDR1's list does not take RDR2's folder or App ID")
check(id(steam + #"\MGS_PW\launcher\launcher.exe"#) == "none", "a program called launcher.exe inside Steam is nobody's (the rule has no program name)")
let gta4s = steam + #"\Grand Theft Auto IV"#
check(id(gta4s, 12210) == "gta4-steam", "GTA IV: The Complete Edition by its App ID")
check(id(gta4s) == "gta4-steam", "GTA IV: The Complete Edition by its Steam folder")
check(id(gta4s + #"\GTAIV\PlayGTAIV.exe"#) == "gta4-steam" && id(gta4s + #"\GTAIV\GTAIV.exe"#) == "gta4-steam", "its programs inside Steam")
check(id(#"C:\Grand Theft Auto IV\GTAIV.exe"#) == "none" && id(#"C:\Games\GTAIV\PlayGTAIV.exe"#) == "none",
      "GTA IV outside a Steam library (the owner's local entry) is not matched: it needs no Launcher")
let gtasa = steam + #"\GTA San Andreas - The Definitive Edition"#
check(id(gtasa, 1547000) == "gtasa-de-steam" && id(gtasa) == "gtasa-de-steam", "GTA San Andreas DE by its App ID and its Steam folder")
check(id(gtasa + #"\PlayGTASanAndreas.exe"#) == "gtasa-de-steam" && id(#"C:\Games\SA\PlayGTASanAndreas.exe"#) == "none",
      "its program inside Steam only")
let unrailed2 = steam + #"\Unrailed! 2 Back on Track"#
check(id(unrailed2, 2211170) == "unrailed-2-back-on-track" && id(unrailed2) == "unrailed-2-back-on-track", "Unrailed! 2 by its App ID and its Steam folder")
check(id(unrailed2 + #"\data_UnrailedGodot_windows_x86_64\Bootstrap.exe"#) == "none" && id(#"C:\Games\Foo\Bootstrap.exe"#) == "none",
      "Bootstrap.exe is too generic a name to be matched on its own")
let re2 = steam + #"\RESIDENT EVIL 2  BIOHAZARD RE2"#
check(id(re2, 883710) == "resident-evil-2" && id(re2) == "resident-evil-2", "Resident Evil 2 by its App ID and its Steam folder (two spaces in the folder's name)")
check(id(re2 + #"\re2.exe"#) == "resident-evil-2" && id(#"C:\Games\RE2\re2.exe"#) == "resident-evil-2", "its program, wherever it is")
let re7 = steam + #"\RESIDENT EVIL 7 biohazard"#
check(id(re7, 418370) == "resident-evil-7" && id(re7) == "resident-evil-7" && id(re7 + #"\re7.exe"#) == "resident-evil-7", "Resident Evil 7 by its App ID, its Steam folder and its program")
let exp33 = steam + #"\Expedition 33"#
check(id(exp33, 1903340) == "clair-obscur-expedition-33", "Clair Obscur: Expedition 33 by its App ID")
check(id(exp33) == "clair-obscur-expedition-33", "Clair Obscur: Expedition 33 by its Steam folder")
check(id(exp33 + #"\Expedition33_Steam.exe"#) == "clair-obscur-expedition-33"
      && id(exp33 + #"\Sandfall\Binaries\Win64\SandFall-Win64-Shipping.exe"#) == "clair-obscur-expedition-33", "its programs inside Steam")
check(id(#"C:\Games\Foo\foo.exe"#) == "none" && id(steam + #"\Portal 2"#, 620) == "none", "other games")
check(id("") == "none" && id("C:\\") == "none", "no path")
print("PASS: Steam games by App ID or steamapps\\common folder, GTA V Enhanced and RDR2 inside and outside Steam, GoT, GoW, Horizon Zero Dawn, Horizon Forbidden West, Rift Apart, Crysis Remastered and MSFS 2024 by their programs, others none")

// The lists themselves.
check(Set(R.all.map(\.id)).count == R.all.count, "ids are unique")
for rec in R.all {
    check(rec.fileText.hasSuffix("\n") && !rec.fileText.hasSuffix("\n\n"), "\(rec.id): one trailing newline")
    check(GameProfile.parse(rec.config).count == rec.config.split(separator: "\n").count - 2, "\(rec.id): every line but the comments parses")
}
check(R.gta5EnhancedSteam.switchSummary == "AVX off, NVIDIA on, Wine's C++ runtime off, fast semaphore waits on, FPS limit 30",
      R.gta5EnhancedSteam.switchSummary)
check(R.gta5EnhancedSteam.summary(home: true) == "AVX off, NVIDIA on, Wine's C++ runtime off", R.gta5EnhancedSteam.summary(home: true))
check(R.note(R.ghostOfTsushima, home: true).contains("1280x720") && !R.note(R.ghostOfTsushima, home: true).contains("semaphore"),
      R.note(R.ghostOfTsushima, home: true))
check(R.note(R.rdr2Steam).contains("@RDR2_CONFIG_LINES@ config lines") && R.note(R.rdr2Steam).contains("this screen's shape at 720 lines") && R.note(nil).contains("no recommended setup"), R.note(R.rdr2Steam))
// Every other game: the standard list; a path that names nothing: none.
check(R.recommendation(windowsPath: #"C:\Games\Foo\foo.exe"#, steamAppID: nil)?.id == "standard"
      && R.recommendation(windowsPath: steam + #"\Portal 2"#, steamAppID: 620)?.id == "standard", "every other game: the standard list")
check(R.recommendation(windowsPath: "", steamAppID: nil) == nil && R.recommendation(windowsPath: "C:\\", steamAppID: nil) == nil,
      "a path that names nothing has none")
check(R.note(R.standard).contains("standard settings: 1 config line.") && R.note(R.standard, home: true) == R.note(R.standard)
      && R.question(R.standard).contains("standard settings"), R.note(R.standard))

// First sight, the player's changes, newer lists and Reset to Recommended.
let key = "madeira.recommended.applied"
UserDefaults.standard.removeObject(forKey: key)
func mark(_ path: String) -> String? { (UserDefaults.standard.dictionary(forKey: key) as? [String: String])?[path.lowercased()] }
func file(_ path: String) -> String { GameProfile(windowsPath: path).text }

var red = LibraryEntry(title: "Red Dead Redemption 2", windowsPath: rdr2, steamAppID: 1174180)
red.display = "fill"
LibraryPrefs.setNvidia(true, for: rdr2)
check(R.prepare(&red), "first sight takes the entry's fields")
check(file(rdr2) == R.rdr2Steam.fileText, "first sight writes the list")
check(red.fastSync == true && red.semaphoreFastPath == false && red.display == nil && red.fpsMode == 3, "first sight's entry fields (30 FPS, build 622)")
check(red.resolution == "1568x720", "this screen's shape at 720 lines")
check(!LibraryPrefs.avx(rdr2) && !LibraryPrefs.nvidia(rdr2) && !LibraryPrefs.wineVCRT(rdr2), "first sight's switches")
check(mark(rdr2)?.hasPrefix("rdr2-steam#\(R.rdr2Steam.version)#") == true, "what was written is recorded")
check(!R.prepare(&red) && file(rdr2) == R.rdr2Steam.fileText, "once")
GameProfile(windowsPath: rdr2).text = R.rdr2Steam.fileText + "fence-chain = 1\n"
check(!R.prepare(&red) && file(rdr2).hasSuffix("fence-chain = 1\n"), "a changed config is the player's")
GameProfile(windowsPath: rdr2).text = ""
check(!R.prepare(&red) && file(rdr2).isEmpty, "an emptied config stays empty")
red.fpsMode = 2
LibraryPrefs.setNvidia(true, for: rdr2)
check(R.reset(&red)?.id == "rdr2-steam" && file(rdr2) == R.rdr2Steam.fileText, "Reset writes the list again")
check(!LibraryPrefs.nvidia(rdr2) && red.fpsMode == 3, "Reset writes the list's switches (its 30 FPS too)")
// A list Madeira wrote that nobody changed follows a newer version: the config file only.
let older = "# an older list\nvram-mb = 2048\n"
GameProfile(windowsPath: rdr2).text = older
var marks = (UserDefaults.standard.dictionary(forKey: key) as? [String: String]) ?? [:]
marks[rdr2.lowercased()] = "rdr2-steam#0#" + String(CoverStore.stableHash(older), radix: 16)
UserDefaults.standard.set(marks, forKey: key)
LibraryPrefs.setAVX(true, for: rdr2)
check(!R.prepare(&red) && file(rdr2) == R.rdr2Steam.fileText, "an untouched older list is updated")
check(LibraryPrefs.avx(rdr2) && !R.prepare(&red), "an update leaves the switches, once")
print("PASS: first sight writes the list and its switches once; changed or emptied configs stay; Reset writes it again; untouched lists follow newer versions")

var gtaEntry = LibraryEntry(title: "GTA V Enhanced", windowsPath: gta, steamAppID: 3240220)
GameProfile(windowsPath: gta).text = "vram-mb = 4096\n"
check(!R.prepare(&gtaEntry) && file(gta) == "vram-mb = 4096\n" && mark(gta) == "" && gtaEntry.fpsMode == 1, "a config of its own stays")
GameProfile(windowsPath: gta).text = ""
check(!R.prepare(&gtaEntry) && file(gta).isEmpty, "and is not filled in later")
check(R.reset(&gtaEntry)?.id == "gta5e-steam" && file(gta) == R.gta5EnhancedSteam.fileText, "GTA V Enhanced Reset")
check(gtaEntry.fpsMode == 3 && gtaEntry.semaphoreFastPath == true && LibraryPrefs.nvidia(gta) && !LibraryPrefs.avx(gta), "its switches")
let gowExe = #"C:\Games\God of War\GoW.exe"#
var gow = LibraryEntry(title: "God of War", windowsPath: gowExe)
gow.config = "dxmt = d3d11.mipClampBC=1"
check(!R.prepare(&gow) && file(gowExe).isEmpty && mark(gowExe) == "", "lines in upstream's config field are the game's own")
check(R.reset(&gow)?.id == "god-of-war" && gow.resolution == "1920x1080" && gow.config == nil, "God of War Reset")
check(LibraryPrefs.screen(gowExe) == "1920x1080" && !LibraryPrefs.safeSync(gowExe), "the home screen's forms of the switches too")
var desk = LibraryEntry(title: "Desktop", windowsPath: #"C:\windows\system32\explorer.exe"#)
desk.desktop = true
check(!R.prepare(&desk) && R.recommendation(for: desk) == nil, "the Desktop has none")
let fooExe = #"C:\Games\Foo\foo.exe"#
var foo = LibraryEntry(title: "Foo", windowsPath: fooExe)
GameProfile(windowsPath: fooExe).text = "fence-chain = 6\n"
check(!R.prepare(&foo) && file(fooExe) == "fence-chain = 6\n" && mark(fooExe) == "", "a game without a list keeps a config of its own")
check(R.reset(&foo)?.id == "standard" && file(fooExe) == R.standard!.fileText, "its Reset writes the standard list")
let barExe = #"C:\Games\Bar\bar.exe"#
var bar = LibraryEntry(title: "Bar", windowsPath: barExe)
check(R.prepare(&bar) && file(barExe) == R.standard!.fileText && bar.resolution == "1408x648" && bar.fpsMode == 1
      && !LibraryPrefs.avx(barExe) && mark(barExe)?.hasPrefix("standard#1#") == true,
      "first sight of a game without a list: the standard list, no switches")
// An untouched standard list gives way to the game's own list later, as on first sight: switches too.
let laterExe = #"C:\Later\GoW.exe"#
GameProfile(windowsPath: laterExe).text = R.standard!.fileText
marks = (UserDefaults.standard.dictionary(forKey: key) as? [String: String]) ?? [:]
marks[laterExe.lowercased()] = "standard#1#" + String(CoverStore.stableHash(R.standard!.fileText), radix: 16)
UserDefaults.standard.set(marks, forKey: key)
var later = LibraryEntry(title: "God of War", windowsPath: laterExe)
check(R.prepare(&later) && file(laterExe) == R.godOfWar.fileText && later.resolution == "1920x1080"
      && LibraryPrefs.screen(laterExe) == "1920x1080", "an untouched standard list gives way to the game's list, switches too")
print("PASS: own configs (the file or upstream's field) stay until Reset; Reset writes every switch of the list; no list of its own: the standard list")

// The madeira-bcd home screen: keyed by the program, its own forms of the switches, drive_c looked up.
let drive = URL(fileURLWithPath: ProcessInfo.processInfo.environment["MADEIRA_TEST_DRIVE"]!, isDirectory: true)
let folder = drive.appendingPathComponent("Games/GTA V Enhanced", isDirectory: true)
try! FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
check(FileManager.default.createFile(atPath: folder.appendingPathComponent("gta5_enhanced.EXE").path, contents: Data()), "fixture")
let play = #"C:\Games\GTA V Enhanced\PlayGTAV.exe"#
check(R.recommendation(windowsPath: play, steamAppID: nil)?.id == "gta5e-other", "drive_c is looked up in any case")
check(R.recommendation(windowsPath: #"C:\Games\GTA V\PlayGTAV.exe"#, steamAppID: nil)?.id == "standard", "a missing game file: the standard list")
R.prepare(windowsPath: play, title: "GTA V Enhanced")
check(file(play) == R.gta5EnhancedOther.fileText && LibraryPrefs.nvidia(play) && !LibraryPrefs.safeSync(play)
      && LibraryPrefs.screen(play) == "1280x720", "the home screen's first sight")
LibraryPrefs.setScreen("", for: play)
check(R.reset(windowsPath: play, title: "GTA V Enhanced")?.id == "gta5e-other" && LibraryPrefs.screen(play) == "1280x720", "the home screen's Reset")
var playEntry = LibraryEntry(title: "GTA V Enhanced", windowsPath: play)
check(!R.prepare(&playEntry), "the library's entry for the same program sees it was written")
check(R.prepare(&playEntry, new: true) && playEntry.resolution == "1280x720" && playEntry.fastSync == true,
      "an entry new to the library takes the fields of a list written before")
var page = LibraryEntry(title: "Red Dead Redemption 2", windowsPath: rdr2, steamAppID: 1174180)
page.display = "fill"
check(R.prepare(&page, new: true) && page.display == nil && page.fastSync == true && file(rdr2) == R.rdr2Steam.fileText,
      "a Steam game's first page made before the library stored its entry")
let gotSteam = steam + #"\Ghost of Tsushima DIRECTOR'S CUT"#
let olderGoT = "# an older list\nswap-mb = 2048\n"
GameProfile(windowsPath: gotSteam).text = olderGoT
marks = (UserDefaults.standard.dictionary(forKey: key) as? [String: String]) ?? [:]
marks[gotSteam.lowercased()] = "ghost-of-tsushima#0#" + String(CoverStore.stableHash(olderGoT), radix: 16)
UserDefaults.standard.set(marks, forKey: key)
var gotEntry = LibraryEntry(title: "Ghost of Tsushima", windowsPath: gotSteam, steamAppID: 2215430)
check(R.prepare(&gotEntry, new: true) && file(gotSteam) == R.ghostOfTsushima.fileText && gotEntry.resolution == "1280x720",
      "a new entry whose untouched older list is updated takes the list's fields too")
let ownExe = #"C:\Games\Ghost Own\GhostOfTsushima.exe"#
GameProfile(windowsPath: ownExe).text = "dxil-tess = 1\n"
var own = LibraryEntry(title: "Ghost of Tsushima", windowsPath: ownExe)
check(!R.prepare(&own, new: true) && mark(ownExe) == "" && own.resolution == "1408x648" && !LibraryPrefs.avx(ownExe),
      "a config of its own stays its own for a new entry too")
let got = #"C:\GoT\GhostOfTsushima.exe"#
R.prepare(windowsPath: got, title: "Ghost of Tsushima")
check(LibraryPrefs.avx(got) && LibraryPrefs.nvidia(got) && LibraryPrefs.screen(got) == "1280x720", "GoT on the home screen")
// Lines in the library entry's upstream config field for the same program are the game's own.
let otherGoW = #"C:\Other\GoW.exe"#
LibraryModel.shared.entries = [LibraryEntry(title: "God of War", windowsPath: otherGoW, config: "dxmt = d3d11.mipClampBC=1")]
R.prepare(windowsPath: otherGoW, title: "God of War")
check(file(otherGoW).isEmpty && mark(otherGoW) == "" && LibraryPrefs.screen(otherGoW).isEmpty, "the library's own lines count on the home screen")
let lib2 = #"D:\Library2\steamapps\common\Red Dead Redemption 2"#
GameProfile(windowsPath: lib2).text = "vram-mb = 2304\n"
LibraryModel.shared.entries = [LibraryEntry(title: "Red Dead Redemption 2", windowsPath: lib2, steamAppID: 1174180)]
R.prepare(windowsPath: lib2 + #"\RDR2.exe"#, title: "Red Dead Redemption 2")
check(file(lib2 + #"\RDR2.exe"#).isEmpty && mark(lib2 + #"\RDR2.exe"#) == "",
      "the library Steam game's own config counts for its program on the home screen")
let gowHome = #"C:\Home\GoW.exe"#
LibraryModel.shared.entries = [LibraryEntry(title: "God of War", windowsPath: gowHome, config: "dxmt = d3d11.mipClampBC=1")]
check(R.reset(windowsPath: gowHome, title: "God of War")?.id == "god-of-war" && file(gowHome) == R.godOfWar.fileText
      && LibraryModel.shared.entries[0].resolution == "1920x1080" && LibraryModel.shared.entries[0].config == nil,
      "a home screen Reset reaches the library entry for the same program")
check(LogStore.shared.lines.contains { $0.hasPrefix("[recommended] Red Dead Redemption 2: rdr2-steam v\(R.rdr2Steam.version) written (first sight)") }, "log line")
UserDefaults.standard.removeObject(forKey: key)
print("PASS: the home screen shares the files and records; Safe thread sync and Screen size take the list's values")

// A newer list, as a download brings it (GameRecommendationsSource.swift puts it in use): the same rules
// apply. An untouched config follows it at its next prepare (the file only), a config the player changed
// is never written, a game seen for the first time and Reset to Recommended take it whole.
LibraryModel.shared.entries = []
let libA = #"E:\Lib1\steamapps\common\Red Dead Redemption 2"#, libB = #"E:\Lib2\steamapps\common\Red Dead Redemption 2"#
var untouched = LibraryEntry(title: "Red Dead Redemption 2", windowsPath: libA, steamAppID: 1174180)
var changed = LibraryEntry(title: "Red Dead Redemption 2", windowsPath: libB, steamAppID: 1174180)
check(R.prepare(&untouched) && R.prepare(&changed) && file(libA) == R.rdr2Steam.fileText && file(libB) == R.rdr2Steam.fileText,
      "first sight with the built-in list")
GameProfile(windowsPath: libB).text = R.rdr2Steam.fileText + "fence-chain = 1\n"
let builtInRDR2 = R.rdr2Steam
var newer = try! RecommendationsFile.parse(try! Data(contentsOf: RecommendationsStore.builtInURL!))
let at = newer.rules.firstIndex { $0.id == "rdr2-steam" }!
newer.version += 1
newer.rules[at].version += 1
newer.rules[at].config.append(RecommendationLine(text: "env.MADEIRA_DEVICE_STATS_EXTRA = 1"))
newer.rules[at].config.append(RecommendationLine(text: "env.MADEIRA_LATER_BUILD = 1", minBuild: 604))
newer.rules[at].switches.avx = true
R.install(newer.list(build: RecommendationsStore.build, origin: .downloaded))
check(R.rdr2Steam.version == builtInRDR2.version + 1 && R.rdr2Steam.fileText == builtInRDR2.fileText + "env.MADEIRA_DEVICE_STATS_EXTRA = 1\n",
      "the newer list in use, without the line for a later build")
LibraryPrefs.setAVX(false, for: libA)
check(!R.prepare(&untouched) && file(libA) == R.rdr2Steam.fileText && !LibraryPrefs.avx(libA),
      "an untouched config follows the newer list, its switches stay")
check(file(libB).hasSuffix("fence-chain = 1\n") && !file(libB).contains("EXTRA") && !R.prepare(&changed) && !file(libB).contains("EXTRA"),
      "a config the player changed is never written")
check(R.reset(&changed)?.version == builtInRDR2.version + 1 && file(libB) == R.rdr2Steam.fileText && LibraryPrefs.avx(libB),
      "Reset to Recommended writes the newer list and its switches")
let libC = #"E:\Lib3\steamapps\common\Red Dead Redemption 2"#
var fresh = LibraryEntry(title: "Red Dead Redemption 2", windowsPath: libC, steamAppID: 1174180)
check(R.prepare(&fresh) && file(libC) == R.rdr2Steam.fileText && LibraryPrefs.avx(libC), "a game seen for the first time takes it whole")
check(LogStore.shared.lines.contains("[recommended] Red Dead Redemption 2: rdr2-steam v\(builtInRDR2.version + 1) written (updated)"),
      "the update's log line")
check(R.followsList(windowsPath: libA) == true && R.followsList(windowsPath: libC) == true, "untouched games follow their list")
GameProfile(windowsPath: libA).text = R.rdr2Steam.fileText + "fence-chain = 1\n"
let ownLib = #"E:\Own\steamapps\common\Red Dead Redemption 2"#
GameProfile(windowsPath: ownLib).text = "vram-mb = 2304\n"
var ownEntry = LibraryEntry(title: "Red Dead Redemption 2", windowsPath: ownLib, steamAppID: 1174180)
check(!R.prepare(&ownEntry) && mark(ownLib) == "", "a config of its own is kept")
check(R.followsList(windowsPath: libA) == false && R.followsList(windowsPath: #"E:\Never\Seen.exe"#) == nil
      && R.followsList(windowsPath: ownLib) == false, "a changed config or one of its own does not; a game never seen: nil")
R.reload()
check(R.active.origin == .builtIn && R.rdr2Steam == builtInRDR2, "the next start reads the built-in list again (nothing was kept)")
UserDefaults.standard.removeObject(forKey: key)
print("PASS: a newer list reaches untouched configs (file only), never a changed one; first sight and Reset take it whole")
'''

with tempfile.TemporaryDirectory(prefix='madeira-recommended-') as directory:
    temporary = Path(directory)
    compiler = shutil.which('swiftc')
    if compiler:
        # what the fixture's build, 602, gets
        rdr2 = next(r for r in rules if r['id'] == 'rdr2-steam')
        rdr2_config_lines = sum(first <= 602 <= last for _, first, last in settings(rdr2['config']))
        rule_count = sum(r.get('minBuild', 0) <= 602 for r in rules)
        (temporary / 'Stubs.swift').write_text(stubs)
        (temporary / 'main.swift').write_text(main.replace('@RDR2_CONFIG_LINES@', str(rdr2_config_lines))
                                              .replace('@RULE_COUNT@', str(rule_count)))
        (temporary / 'drive').mkdir()
        (temporary / 'configs').mkdir()
        (temporary / 'recs').mkdir()
        binary = temporary / 'recommended'
        subprocess.run([compiler] + [str(app / name) for name in ('GameRecommendations.swift', 'GameRecommendationsList.swift',
                                                                  'GameRecommendationsSource.swift', 'GameRecommendationsApply.swift')]
                       + [str(temporary / 'Stubs.swift'), str(temporary / 'main.swift'), '-o', str(binary)], check=True)
        env = dict(os.environ, MADEIRA_TEST_DRIVE=str(temporary / 'drive'), MADEIRA_TEST_CONFIGS=str(temporary / 'configs'),
                   BCD_TEST_RECOMMENDATIONS=str(recs_path), BCD_TEST_RECS_DIR=str(temporary / 'recs'))
        subprocess.run([str(binary)], check=True, env=env)
    elif args.require_swift:
        raise SystemExit('Swift compiler required for the recommended-settings fixture')
    else:
        print('SKIP: Swift compiler unavailable locally; macOS CI must run this check with --require-swift')
