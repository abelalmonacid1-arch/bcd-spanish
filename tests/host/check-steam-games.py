#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 125hz
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
"""Steam games in the library (app/Madeira/SteamGames.swift), on the host."""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
app = root / 'app/Madeira'
SWIFTC = os.environ.get('SWIFTC') or shutil.which('swiftc') or str(Path.home() / '.local/share/swiftly/bin/swiftc')
failures = 0


def require(condition, label):
    global failures
    print(('PASS: ' if condition else 'FAIL: ') + label)
    if not condition:
        failures += 1


games = (app / 'SteamGames.swift').read_text()
owned_source = (app / 'SteamOwnedLibrary.swift').read_text()
fetcher = (app / 'SwiftSteam/Library/SteamLibraryFetcher.swift').read_text()
dock = (app / 'MadeiraDock.swift').read_text()
rules = games[games.index('// MARK: - Rules'):games.index('// MARK: - Model')]

# ------------------------------------------------------------------ compiled
head = dock[dock.index('enum DockPerformancePolicy {'):dock.index('enum MadeiraDock {')]
body = (dock[dock.index('enum MadeiraDock {'):dock.index('    @MainActor private static var lastReport =')] +
        dock[dock.index("    /// The host's environment for one launch."):])
stubs = r'''
enum ExternalDrives { static var steamLibraries: [String] { [] } }
import Foundation
#if canImport(Glibc)
import Glibc
#else
import Darwin
#endif
enum SteamSignIn {
    static func flag(_ name: String, default fallback: Bool) -> Bool { getenv(name).map { String(cString: $0) != "0" } ?? fallback }
}
enum SteamLog { static func event(_ m: String) {}; static func trace(_ m: @autoclosure () -> String) {} }
enum MemoryRights { static let lacking = false }   // round 624 (agent N S13): MadeiraDock's result-46 words read it; the install has the limit here
enum MadeiraConfig { static func get(_ key: String) -> String? { nil }; static func set(_ key: String, _ value: String?) {} }   // SteamLanguage (SteamAppInfo.swift)
enum SteamRuntimeFiles {
    // night round 2026-11-11 (W-DOCK M11): MadeiraDock.validate asks the client files' build; the stand-in calls every client supported
    enum ClientStatus: Equatable { case missing, supported, unsupported(sha: String) }
    static func clientStatus(drive: URL) -> ClientStatus {
        FileManager.default.fileExists(atPath: drive.appendingPathComponent(relativeRoot).appendingPathComponent("steamclient64.dll").path) ? .supported : .missing
    }
    static let supportedClientSHA256: Set<String> = []
    static func unsupportedClientWords(sha: String) -> String { "unsupported \(sha)" }
    static let relativeRoot = "Program Files (x86)/Steam"
    static let windowsRoot = "C:\\Program Files (x86)\\Steam"
}
'''
owned_game = owned_source[owned_source.index('struct SteamOwnedGame:'):owned_source.index('// MARK: - Playtime')]
vdf = fetcher[fetcher.index('// MARK: - Simple VDF Binary Parser'):]
checks = r'''
import Foundation
#if canImport(Glibc)
import Glibc
#else
import Darwin
#endif
var failures = 0
func require(_ condition: @autoclosure () -> Bool, _ label: String) {
    if condition() { print("PASS: " + label) } else { print("FAIL: " + label); failures += 1 }
}
func write(_ url: URL, _ text: String) throws {
    try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    try Data(text.utf8).write(to: url)
}
func record(_ appID: Int, _ name: String, _ folder: String, flags: Int) -> String {
    "\"AppState\"\n{\n\t\"appid\"\t\t\"\(appID)\"\n\t\"Universe\"\t\t\"1\"\n\t\"name\"\t\t\"\(name)\"\n\t\"StateFlags\"\t\t\"\(flags)\"\n" +
    "\t\"installdir\"\t\t\"\(folder)\"\n\t\"buildid\"\t\t\"100\"\n}\n"
}

@main struct Checks {
    static func main() throws {
        typealias R = SteamGamesRules
        let fm = FileManager.default
        let drive = fm.temporaryDirectory.appendingPathComponent("madeira-steam-games-" + UUID().uuidString)
        defer { try? fm.removeItem(at: drive) }
        // Madeira's Steam library, as Steam's client lays it out.
        let apps = drive.appendingPathComponent("Program Files (x86)/Steam/steamapps")
        try write(apps.appendingPathComponent("appmanifest_4242.acf"), record(4242, "Fixture Game", "Fixture Game", flags: 4))
        try fm.createDirectory(at: apps.appendingPathComponent("common/Fixture Game"), withIntermediateDirectories: true)
        try write(apps.appendingPathComponent("appmanifest_4343.acf"), record(4343, "Second Fixture", "Second", flags: 1026))
        try write(apps.appendingPathComponent("appmanifest_bad.acf"), "not a record")
        try write(apps.appendingPathComponent("appmanifest_4444.acf"), record(4444, "Escape", "../x", flags: 4))

        let found = MadeiraDock.games(drive: drive)
        require(found.map(\.id) == [4242, 4343], "Dock's discovery finds the valid records, sorted by name: \(found.map(\.id))")
        let first = found.first { $0.id == 4242 }
        require(first?.installed == true && first?.installDir == "Fixture Game" && first?.library == "Program Files (x86)/Steam/steamapps",
                "a fully installed game (StateFlags 4) in Madeira's Steam library")
        require(found.first { $0.id == 4343 }?.installed == false, "an update in progress is not offered for Play")
        require(first?.windowsInstallPath == "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Fixture Game", "Windows install path")
        // The size a Game details page shows comes from the install record.
        try write(apps.appendingPathComponent("appmanifest_4545.acf"),
                  record(4545, "Sized", "Sized", flags: 4).replacingOccurrences(of: "\n}\n", with: "\n\t\"SizeOnDisk\"\t\t\"12345\"\n}\n"))
        require(SteamInstallFiles.sizeOnDisk(appID: 4545, steamApps: apps) == 12345 &&
                SteamInstallFiles.sizeOnDisk(appID: 4242, steamApps: apps) == nil, "install size from the record's SizeOnDisk")
        try fm.removeItem(at: apps.appendingPathComponent("appmanifest_4545.acf"))

        require(R.items(installed: found, owned: [], search: "").count == 2 && R.items(installed: found, owned: [], search: "  ").count == 2,
                "empty search shows all")
        require(R.items(installed: found, owned: [], search: "second").map(\.id) == [4343], "search is case-insensitive on the name")
        require(R.items(installed: found, owned: [], search: "nothing").isEmpty, "search without a match")

        // Owned games (from the account) merged with what Steam installed.
        func own(_ id: Int, _ name: String, build: Int = 100, extra: String = "") -> SteamOwnedGame {
            let vdf = "\"appinfo\" { \"common\" { \"name\" \"\(name)\" \"type\" \"Game\" \"oslist\" \"windows\" \(extra) } " +
                "\"config\" { \"installdir\" \"\(name)\" } " +
                "\"depots\" { \"\(id + 1)\" { \"manifests\" { \"public\" { \"gid\" \"77\" \"download\" \"5\" } } } " +
                "\"branches\" { \"public\" { \"buildid\" \"\(build)\" } } } }"
            return SteamOwnedGame(SteamAppInfo.parse(appID: UInt32(id), from: Data(vdf.utf8))!)
        }
        let owned = [own(4242, "Fixture Game"), own(5001, "Beta"), own(5000, "Alpha"), own(5002, "Gamma")]
        let merged = R.items(installed: found, owned: owned, search: "")
        require(merged.map(\.id) == [4242, 4343, 5000, 5001, 5002], "installed games first, then owned ones, each by name: \(merged.map(\.id))")
        require(merged.first { $0.id == 4242 }.map { $0.installed != nil && $0.owned != nil } == true, "a game both installed and owned is one item")
        require(merged.first { $0.id == 4343 }.map { $0.installed != nil && $0.owned == nil && $0.name == "Second Fixture" } == true,
                "an installed game the account does not list keeps its install record's name")
        require(R.items(installed: found, owned: owned, search: "ALPHA").map(\.id) == [5000], "search covers owned games, without case")
        require(R.items(installed: [], owned: [], search: "").isEmpty, "nothing installed and nothing owned: no items")

        // The build an update compares with comes from the game's owned build.
        require(owned[0].buildID == 100 && owned[0].installDir == "Fixture Game" && owned[0].folderName == "Fixture Game",
                "the owned game carries the PICS build and install folder")

        require(R.blocker(installed: true, client: true, signedIn: true) == nil, "Play offered when installed, client ready, signed in")
        require(R.blocker(installed: false, client: true, signedIn: true)?.contains("partly installed") == true, "not installed first")
        require(R.blocker(installed: true, client: false, signedIn: true)?.contains("client components") == true, "client components next")
        require(R.blocker(installed: true, client: true, signedIn: false)?.contains("Sign in") == true, "sign-in last")
        require(R.blocker(installed: true, client: true, signedIn: true, updating: true)?.contains("still downloading") == true,
                "no Play while the game is being downloaded")

        let cover = R.cover(4242)
        require(cover?.scheme == "https" && cover?.host == "cdn.cloudflare.steamstatic.com" && cover?.path.contains("/4242/") == true,
                "artwork from Steam's public store CDN by App ID")
        require(R.cover(0) == nil, "no artwork URL for an invalid App ID")

        // Artwork candidates: PICS capsule, legacy path, a demo's full game, header image.
        let art = own(6000, "Artful", extra: "\"library_assets_full\" { \"library_capsule\" { \"image\" { \"english\" \"abc123/library_capsule.jpg\" } } } " +
                                            "\"header_image\" { \"english\" \"def456/header.jpg\" } \"parent\" \"6100\"")
        let urls = R.artwork(appID: 6000) { $0 == 6000 ? art : nil }
        require(urls.map(\.absoluteString) == [
            "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/6000/abc123/library_capsule.jpg",
            "https://cdn.cloudflare.steamstatic.com/steam/apps/6000/library_600x900.jpg",
            "https://cdn.cloudflare.steamstatic.com/steam/apps/6100/library_600x900.jpg",
            "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/6000/def456/header.jpg"], "artwork candidates in order: \(urls)")
        require(R.artwork(appID: 7) { _ in nil }.map(\.absoluteString) == ["https://cdn.cloudflare.steamstatic.com/steam/apps/7/library_600x900.jpg"],
                "unknown game: the legacy path only")
        require(R.safeAssetName("a1/b2.jpg") && !R.safeAssetName("../x") && !R.safeAssetName("/x") && !R.safeAssetName("a b") &&
                !R.safeAssetName("a?b=c") && !R.safeAssetName("a#b") && !R.safeAssetName("") && !R.safeAssetName("caf\u{e9}.jpg"),
                "artwork names are plain relative paths")
        // "Start with: The game": Steam's launch configuration names the program (SteamDirectStart).
        typealias D = SteamDirectStart
        let launchVDF = "\"appinfo\" { \"common\" { \"name\" \"Direct\" \"type\" \"Game\" \"oslist\" \"windows\" } " +
            "\"config\" { \"installdir\" \"Direct\" \"launch\" { " +
            "\"3\" { \"executable\" \"Bin64\\\\Game.exe\" \"arguments\" \" -dx11 -skipintro \" \"type\" \"default\" \"config\" { \"oslist\" \"windows\" \"osarch\" \"64\" } } " +
            "\"0\" { \"executable\" \"bin32\\game.exe\" \"type\" \"default\" \"config\" { \"oslist\" \"windows\" \"osarch\" \"32\" } } " +
            "\"1\" { \"executable\" \"server/srv.exe\" \"type\" \"server\" } " +
            "\"2\" { \"executable\" \"Direct.app\" \"config\" { \"oslist\" \"macos\" } } " +
            "\"4\" { \"executable\" \"beta/game.exe\" \"config\" { \"betakey\" \"public-beta\" } } " +
            "\"5\" { \"executable\" \"..\\escape.exe\" \"type\" \"default\" } " +
            "\"6\" { \"executable\" \"tools/launcher.exe\" \"workingdir\" \"Missing\" \"type\" \"option1\" \"config\" { \"osarch\" \"64\" } } " +
            "\"7\" { \"executable\" \"tools/launcher.exe\" \"workingdir\" \"DATA\" \"type\" \"option2\" } " +
            "\"x\" { \"executable\" \"not-numbered.exe\" } \"8\" { \"arguments\" \"-no-program\" } " +
            "} } \"depots\" { \"77\" { \"manifests\" { \"public\" { \"gid\" \"1\" } } } } }"
        let directInfo = SteamAppInfo.parse(appID: 7000, from: Data(launchVDF.utf8))!
        require(directInfo.launches.map(\.executable) == ["bin32\\game.exe", "server/srv.exe", "Direct.app", "Bin64\\Game.exe",
                                                          "beta/game.exe", "..\\escape.exe", "tools/launcher.exe", "tools/launcher.exe"],
                "config.launch is read in Steam's numeric order, without entries that name no program: \(directInfo.launches.map(\.executable))")
        require(directInfo.launches[1].type == "server" && directInfo.launches[4].betaKey == "public-beta" &&
                directInfo.launches[2].oslist == "macos" && directInfo.launches[3].osarch == "64",
                "each entry keeps its type, platform, architecture and beta branch")
        require(SteamOwnedGame(directInfo).launches == directInfo.launches, "the owned library caches the launch configuration")
        let oldCache = #"{"id":1,"name":"Old","installDir":"Old","buildID":1}"#
        require((try? JSONDecoder().decode(SteamOwnedGame.self, from: Data(oldCache.utf8)))?.launches == nil,
                "an older cache without it still loads (the configuration is then asked of Steam once)")
        var many = [String: Any]()
        for i in 0..<40 { many[String(i)] = ["executable": "g\(i).exe"] }
        many["41"] = ["executable": String(repeating: "a", count: 600)]
        require(SteamLaunchOption.parse(many).count == 32, "at most 32 entries are read")
        require(SteamLaunchOption.parse(["0": ["executable": "g.exe", "arguments": String(repeating: "a", count: 3000)]]).isEmpty,
                "oversized text drops the entry")

        require(D.relativePath("Bin64\\\\Game.exe") == "Bin64/Game.exe" && D.relativePath(".\\bin\\game.exe") == "bin/game.exe" &&
                D.relativePath("") == "" && D.relativePath(".") == "", "Steam's paths in slash form")
        for bad in ["C:\\game.exe", "/abs/game.exe", "\\abs\\game.exe", "a/../b.exe", "..", "a\u{1}b.exe", "a|b.exe", "a:b"] {
            require(D.relativePath(bad) == nil, "not a path inside the install folder: \(bad.debugDescription)")
        }

        let install = drive.appendingPathComponent("Program Files (x86)/Steam/steamapps/common/Direct")
        for file in ["bin64/game.exe", "bin32/game.exe", "server/srv.exe", "beta/game.exe", "tools/launcher.exe", "data/readme.txt",
                     "Direct.app", "notes.txt", "deep/1/2/3/4/5/6/7/too-deep.exe"] {
            try write(install.appendingPathComponent(file), "x")
        }
        try write(drive.appendingPathComponent("Program Files (x86)/Steam/steamapps/common/escape.exe"), "x")
        try fm.createSymbolicLink(at: install.appendingPathComponent("loop"), withDestinationURL: install)
        let options = directInfo.launches
        let sparse = SteamLaunchOption.parse([
            "1": ["executable": "tools/launcher.exe", "type": "default"],
            "7": ["executable": "tools/launcher.exe", "config": ["ownsdlc": "17"]],
        ])
        require(sparse.map(\.index) == [1, 7] && D.choose(sparse, installFolder: install)?.launchIndex == 1,
                "a launch table without zero keeps its original keys, not array offsets")
        require(D.choose(Array(sparse.suffix(1)), installFolder: install) == nil, "DLC-only entries are not the game")
        require(SteamLaunchOption.parse(["-1": ["executable": "g.exe"], "2147483648": ["executable": "g.exe"]]).isEmpty,
                "negative and oversized launch keys are rejected")
        let legacyLaunch = try JSONDecoder().decode(SteamLaunchOption.self,
            from: Data(#"{"executable":"g.exe","arguments":"","workingDir":"","type":"","oslist":"","osarch":"","betaKey":""}"#.utf8))
        require(legacyLaunch.index == nil && legacyLaunch.requiredDLC == nil, "older launch caches load without inventing a zero key")
        require(D.choose(options, installFolder: install) == D.Choice(program: "bin64/game.exe", arguments: "-dx11 -skipintro", folder: nil, launchIndex: 3),
                "Steam's 64-bit default entry, found without case, with its arguments: \(String(describing: D.choose(options, installFolder: install)))")
        try fm.removeItem(at: install.appendingPathComponent("bin64"))
        require(D.choose(options, installFolder: install) == D.Choice(program: "bin32/game.exe", arguments: "", folder: nil, launchIndex: 0),
                "its program missing: the next default entry (32-bit); never the server, macOS, beta or escaping entries")
        try fm.removeItem(at: install.appendingPathComponent("bin32"))
        require(D.choose(options, installFolder: install) == D.Choice(program: "tools/launcher.exe", arguments: "", folder: "data", launchIndex: 7),
                "then the other options in Steam's order; one whose working folder is missing is passed over")
        require(D.choose(Array(options.prefix(6)), installFolder: install) == nil, "nothing that runs here: no choice (the Program picker decides)")
        require(D.choose([SteamLaunchOption(executable: "tools/launcher.exe", workingDir: ".")], installFolder: install)?.folder == "",
                "working folder \".\" is the install folder")
        require(D.choose([SteamLaunchOption(executable: "Direct.app")], installFolder: install) == nil, "only Windows programs")
        require(D.choose([SteamLaunchOption(executable: "loop/tools/launcher.exe")], installFolder: install)?.program == "loop/tools/launcher.exe",
                "a program is found through a link that stays inside the install folder")
        require(D.onDisk("..", in: install, directory: true) == nil && D.onDisk("x/../../escape.exe", in: install, directory: false) == nil,
                "never outside the install folder")
        try write(install.appendingPathComponent("_CommonRedist/DirectX/Jun2010/DXSETUP.exe"), "x")
        let programs = D.programs(in: install)
        require(programs == ["beta/game.exe", "server/srv.exe", "tools/launcher.exe"],
                "the Program picker lists the folder's .exe files, sorted, not through linked folders or deeper than six: \(programs)")
        require(!programs.contains("_CommonRedist/DirectX/Jun2010/DXSETUP.exe"),
                "_CommonRedist/DirectX/Jun2010/DXSETUP.exe is ignored by SteamDirectStart.programs(in:)")
        // The card's bits and graphics API describe the program "The game" would start.
        require(D.program(picked: "SERVER/srv.EXE", options: options, installFolder: install) == "server/srv.exe",
                "pills: the user's picked program first, spelt as on disk")
        require(D.program(picked: "gone.exe", options: options, installFolder: install) == "tools/launcher.exe" &&
                D.program(picked: nil, options: options, installFolder: install) == "tools/launcher.exe",
                "pills: else the program of Steam's launch configuration")
        require(D.program(picked: nil, options: nil, installFolder: install) == nil &&
                D.program(picked: nil, options: [], installFolder: install) == nil &&
                D.program(picked: nil, options: Array(options.prefix(6)), installFolder: install) == nil,
                "pills: several programs and no usable launch configuration: unknown (only the size), never guessed from names")
        let single = drive.appendingPathComponent("Program Files (x86)/Steam/steamapps/common/Single")
        try write(single.appendingPathComponent("bin/only.exe"), "x")
        try write(single.appendingPathComponent("readme.txt"), "x")
        require(D.program(picked: nil, options: nil, installFolder: single) == "bin/only.exe", "pills: else the install folder's only program")
        require(D.program(picked: "../Direct/tools/launcher.exe", options: nil, installFolder: single) == "bin/only.exe",
                "pills: a picked program never leaves the install folder")
        let cmdGame = drive.appendingPathComponent("Program Files (x86)/Steam/steamapps/common/CmdGame")
        try write(cmdGame.appendingPathComponent("start.cmd"), "x")
        require(D.programs(in: cmdGame) == ["start.cmd"] && D.program(picked: nil, options: nil, installFolder: cmdGame) == "start.cmd",
                "a .cmd startup file in a Steam game's folder is listed and chosen by SteamDirectStart")
        let redistOnly = drive.appendingPathComponent("Program Files (x86)/Steam/steamapps/common/RedistOnly")
        try write(redistOnly.appendingPathComponent("_CommonRedist/DirectX/Jun2010/DXSETUP.exe"), "x")
        require(D.programs(in: redistOnly).isEmpty,
                "_CommonRedist/DirectX/Jun2010/DXSETUP.exe is ignored by SteamDirectStart.programs(in:) when redist only")
        require(D.program(picked: nil, options: nil, installFolder: redistOnly) == nil,
                "pills: no program picked when only redistributables are present")
        require(D.blocker(installed: false, program: "a.exe")?.contains("partly installed") == true &&
                D.blocker(installed: true, program: "a.exe", updating: true)?.contains("still downloading") == true &&
                D.blocker(installed: true, program: nil)?.contains("Program") == true &&
                D.blocker(installed: true, program: "") != nil && D.blocker(installed: true, program: "a.exe") == nil,
                "Play for \"The game\": installed, not updating, a program chosen; no client or sign-in needed")

        // Steamworks Common Redistributables (228980) before a Dock start (SteamSharedRedist):
        // Counter-Strike 2's record as Valve's client wrote it on the owner's iPhone (2026-10-21).
        typealias SR = SteamSharedRedist
        let head730 = "\"AppState\"\n{\n\t\"appid\"\t\t\"730\"\n\t\"name\"\t\t\"Counter-Strike 2\"\n\t\"StateFlags\"\t\t\"4\"\n" +
            "\t\"installdir\"\t\t\"Counter-Strike Global Offensive\"\n\t\"buildid\"\t\t\"26087496\"\n\t\"InstalledDepots\"\n\t{\n" +
            "\t\t\"2347770\"\n\t\t{\n\t\t\t\"manifest\"\t\t\"6962766052972832680\"\n\t\t\t\"size\"\t\t\"65024032313\"\n\t\t}\n\t}\n"
        let tail730 = "\t\"UserConfig\"\n\t{\n\t\t\"language\"\t\t\"english\"\n\t\t\"DisabledDLC\"\t\t\"2279721\"\n\t}\n}\n"
        let shared730 = "\t\"SharedDepots\"\n\t{\n\t\t\"228988\"\t\t\"228980\"\n\t\t\"228990\"\t\t\"228980\"\n\t}\n"
        let cs2 = SR.withoutOwner(head730 + shared730 + tail730, appID: 730)
        require(cs2?.text == head730 + tail730 && cs2?.depots == [228988, 228990],
                "shared redist: both 228980 entries and the then empty block come out, every other byte stays")
        let mixed = SR.withoutOwner(head730 + "\t\"SharedDepots\"\n\t{\n\t\t\"1899671\"\t\t\"1899670\"\n\t\t\"228990\"\t\t\"228980\"\n\t}\n" + tail730, appID: 730)
        require(mixed?.text == head730 + "\t\"SharedDepots\"\n\t{\n\t\t\"1899671\"\t\t\"1899670\"\n\t}\n" + tail730 && mixed?.depots == [228990],
                "shared redist: another owner's entry (GTA V's 1899670) stays")
        require(SR.withoutOwner(head730 + "\t\"SharedDepots\"\n\t{\n\t\t\"1899671\"\t\t\"1899670\"\n\t}\n" + tail730, appID: 730) == nil,
                "shared redist: a record naming no 228980 entry is left alone")
        require(SR.withoutOwner(head730 + tail730, appID: 730) == nil, "shared redist: a record without SharedDepots is left alone")
        require(SR.withoutOwner(head730 + shared730 + tail730, appID: 731) == nil, "shared redist: a record of another app is left alone")
        require(SR.withoutOwner(head730 + "\t\"SharedDepots\"\n\t{\n\t\t\"228988\"\t\t\"228980\" // x\n\t}\n" + tail730, appID: 730) == nil &&
                SR.withoutOwner(head730 + "\t\"SharedDepots\" {\n\t\t\"228988\"\t\t\"228980\"\n\t}\n" + tail730, appID: 730) == nil &&
                SR.withoutOwner(head730 + shared730 + shared730 + tail730, appID: 730) == nil,
                "shared redist: any shape other than Valve's plain one is left alone")
        let crlf = (head730 + shared730 + tail730).replacingOccurrences(of: "\n", with: "\r\n")
        require(SR.withoutOwner(crlf, appID: 730)?.text == (head730 + tail730).replacingOccurrences(of: "\n", with: "\r\n"),
                "shared redist: CRLF line ends are kept")

        let redistApps = drive.appendingPathComponent("redist-steamapps")
        let rec730 = redistApps.appendingPathComponent("appmanifest_730.acf")
        let rec228980 = redistApps.appendingPathComponent("appmanifest_228980.acf")
        func owner(_ flags: Int) -> String {
            "\"AppState\"\n{\n\t\"appid\"\t\t\"228980\"\n\t\"name\"\t\t\"Steamworks Common Redistributables\"\n\t\"StateFlags\"\t\t\"\(flags)\"\n" +
            "\t\"installdir\"\t\t\"Steamworks Shared\"\n\t\"buildid\"\t\t\"0\"\n\t\"InstalledDepots\"\n\t{\n\t}\n}\n"
        }
        try write(rec730, head730 + shared730 + tail730)
        try write(rec228980, owner(4))
        require(SR.prepare(appID: 730, steamApps: redistApps) == nil &&
                (try? String(contentsOf: rec730, encoding: .utf8)) == head730 + shared730 + tail730,
                "shared redist: with 228980 fully installed nothing changes (that start works today)")
        try write(rec228980, owner(2))
        let line = SR.prepare(appID: 730, steamApps: redistApps)
        require(line == "[dock-shared-redist] app=730 owner=228980 owner-state=2 removed depots=228988,228990" &&
                (try? String(contentsOf: rec730, encoding: .utf8)) == head730 + tail730,
                "shared redist: 228980 \"Update Required\" (StateFlags 2, as on the owner's iPhone): the entries come out: \(line ?? "nil")")
        require(SR.prepare(appID: 730, steamApps: redistApps) == nil, "shared redist: a second start finds nothing to change")
        try fm.removeItem(at: rec228980)
        try write(rec730, head730 + shared730 + tail730)
        require(SR.prepare(appID: 730, steamApps: redistApps)?.contains("owner-state=missing") == true,
                "shared redist: no 228980 record at all counts as not ready")
        require(SR.prepare(appID: 999, steamApps: redistApps) == nil, "shared redist: a game without a record is left alone")
        if failures > 0 { print("FAILURES: \(failures)"); exit(1) }
        print("PASS: all Steam games Swift checks")
    }
}
'''
with tempfile.TemporaryDirectory(prefix='madeira-steam-games-') as tmp:
    tmp = Path(tmp)
    (tmp / 'stubs.swift').write_text(stubs + head)
    (tmp / 'dock.swift').write_text(('import Foundation\n#if canImport(Glibc)\nimport Glibc\n#else\nimport Darwin\n#endif\n'
        '#if canImport(Network)\nimport Network\n#else\n'
        '/* Linux: no Network framework; DockOffline only needs these names. */\n'
        'final class NWPathMonitor { struct Path { enum Status { case satisfied, unsatisfied, requiresConnection }; '
        'var status = Status.satisfied }; var currentPath = Path(); func start(queue: DispatchQueue) {} }\n#endif\n') + body)
    (tmp / 'rules.swift').write_text('import Foundation\n' + rules)
    (tmp / 'owned.swift').write_text('import Foundation\n' + owned_game + '\n' + vdf)
    (tmp / 'checks.swift').write_text(checks)
    exe = tmp / 'check'
    build = subprocess.run([SWIFTC, '-parse-as-library', '-swift-version', '5', '-sanitize=address', '-o', str(exe),
                            str(tmp / 'stubs.swift'), str(tmp / 'dock.swift'), str(tmp / 'rules.swift'),
                            str(tmp / 'checks.swift'), str(tmp / 'owned.swift'), str(app / 'SteamKeyValues.swift'),
                            str(app / 'SteamInstall.swift'), str(app / 'ExternalStorage.swift'), str(app / 'SwiftSteam/Library/SteamAppInfo.swift')],
                           capture_output=True, text=True)
    require(build.returncode == 0, 'production Steam games rules and Dock discovery compile on the host')
    if build.returncode:
        sys.stdout.write(build.stderr[-4000:])
    else:
        run = subprocess.run([str(exe)], env=dict(os.environ, ASAN_OPTIONS='detect_leaks=0'), capture_output=True, text=True)
        sys.stdout.write(run.stdout)
        if run.returncode:
            sys.stdout.write(run.stderr[-4000:])
        require(run.returncode == 0, 'Steam games checks pass under AddressSanitizer')

if failures:
    print(f'check-steam-games: {failures} FAILED')
    sys.exit(1)
print('check-steam-games: PASS')
