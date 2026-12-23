#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 125hz
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
# Portions copyright 2026 Russell Barton: code taken from https://github.com/thebcd69/bcd-games (pull request #46 by rbarton124)
# under GPL-3.0-or-later with the Madeira Converter Exception and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""Madeira Dock's app-side contract, compiled from production Swift on the host.

Synthetic data only: no Steam, Wine or credentials. Covers the JIT pool policy
(opt-in, Dock-only), installed-game discovery from Steam's own app manifests and
library list, launch validation, the one-use transfer envelope, the host's
environment (including the Dock-only image-retire switch) and launch arguments,
and the one-launch request.
"""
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


dock = (app / 'MadeiraDock.swift').read_text()

# ------------------------------------------------------------------ compiled
head = dock[dock.index('enum DockPerformancePolicy {'):dock.index('enum MadeiraDock {')]
body = (dock[dock.index('enum MadeiraDock {'):dock.index('    @MainActor private static var lastReport =')] +
        dock[dock.index("    /// The host's environment for one launch."):])
stubs = r'''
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
enum SteamRuntimeFiles {
    static let relativeRoot = "Program Files (x86)/Steam"
    static let windowsRoot = "C:\\Program Files (x86)\\Steam"
    // Night round 2026-11-11 (A1 S7): the client check validate() asks; the stub reads only the file's existence (the real hash check is
    // tests/host/check-dock-client-status.py's).
    enum ClientStatus: Equatable { case missing, supported, unsupported(sha: String) }
    static let supportedClientSHA256: Set<String> = []
    static func clientStatus(drive: URL) -> ClientStatus {
        FileManager.default.fileExists(atPath: drive.appendingPathComponent(relativeRoot + "/steamclient64.dll").path) ? .supported : .missing
    }
    static func unsupportedClientWords(sha: String) -> String { "unsupported client build " + sha.prefix(12) }
}
enum ExternalDrives { static var steamLibraries: [String] { [] } }   /* no external drive opened (Madeira #464's stub) */
'''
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
func env(_ name: String) -> String? { getenv(name).map { String(cString: $0) } }
func manifest(_ body: String) -> Data { Data(("\"AppState\"\n{\n" + body + "\n}\n").utf8) }
func write(_ url: URL, _ text: String) throws {
    try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    try Data(text.utf8).write(to: url)
}
func jwt(_ claims: String) -> String {
    let p = Data(claims.utf8).base64EncodedString().replacingOccurrences(of: "=", with: "").replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
    return "eyJhbGciOiJFZERTQSJ9." + p + ".c2ln"
}

@main struct Checks {
    static func main() throws {
        // Pool policy: only a Dock launch that opted in gets the compact pool.
        require(DockPerformancePolicy.sessionPoolMB(standard: 896, dock: false, compact: true) == 896, "no Dock launch: standard pool")
        require(DockPerformancePolicy.sessionPoolMB(standard: 896, dock: true, compact: false) == 896, "Dock without the option: standard pool")
        require(DockPerformancePolicy.sessionPoolMB(standard: 896, dock: true, compact: true) == 512, "Dock with the option: 512 MB")
        require(DockPerformancePolicy.sessionPoolMB(standard: 384, dock: true, compact: true) == 384, "never larger than the standard pool")
        require(MadeiraDock.takeLaunchRequest() == (false, false), "no request by default")
        MadeiraDock.requestLaunch(compactPool: true)
        require(MadeiraDock.takeLaunchRequest() == (true, true), "a Dock launch request is read once")
        require(MadeiraDock.takeLaunchRequest() == (false, false), "and cleared for later launches")

        // App manifests.
        let good = manifest(#""appid" "4000" "name" "Fixture" "installdir" "Fixture Game" "StateFlags" "4" "CheckGuid" { "0" "bin\\game.exe" }"#)
        let game = MadeiraDock.game(manifest: good, library: "Program Files (x86)/Steam/steamapps")!
        require(game.id == 4000 && game.name == "Fixture" && game.installed && game.customExecutables, "installed manifest with custom executables")
        require(game.windowsInstallPath == "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Fixture Game", "expected install path for the host")
        let updating = MadeiraDock.game(manifest: manifest(#""appid" "4001" "installdir" "B" "StateFlags" "6""#), library: "L")!
        require(updating.installed && !updating.customExecutables && updating.name == "Steam app 4001", "installed plus update-required counts as installed; unnamed apps get a label")
        require(!MadeiraDock.game(manifest: manifest(#""appid" "4002" "installdir" "C" "StateFlags" "2""#), library: "L")!.installed, "not fully installed")
        for (label, body) in [("parent folder", #""appid" "1" "installdir" "..""#), ("separator", #""appid" "1" "installdir" "a\\b""#),
                              ("slash", #""appid" "1" "installdir" "a/b""#), ("drive", #""appid" "1" "installdir" "C:x""#),
                              ("App ID 0", #""appid" "0" "installdir" "a""#), ("App ID too large", #""appid" "4294967295" "installdir" "a""#),
                              ("no install folder", #""appid" "5""#)] {
            require(MadeiraDock.game(manifest: manifest(body), library: "L") == nil, "rejected: \(label)")
        }
        require(MadeiraDock.game(manifest: Data("\"Other\" { }".utf8), library: "L") == nil, "not an app manifest")
        require(MadeiraDock.game(manifest: Data(count: (1 << 20) + 1), library: "L") == nil, "oversized manifest")
        require(MadeiraDock.libraryRelative("C:\\Games\\Library") == "Games/Library/steamapps", "C: library folder")
        require(MadeiraDock.libraryRelative("D:\\Games") == nil && MadeiraDock.libraryRelative("C:\\..\\x") == nil &&
                MadeiraDock.libraryRelative("C:\\") == nil, "other drives, parent references and the root are ignored")

        // Discovery in a synthetic drive_c.
        let drive = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("dock-contract-\(getpid())/drive_c")
        defer { try? FileManager.default.removeItem(at: drive.deletingLastPathComponent()) }
        let apps = drive.appendingPathComponent("Program Files (x86)/Steam/steamapps")
        try write(apps.appendingPathComponent("appmanifest_20.acf"), "\"AppState\" { \"appid\" \"20\" \"name\" \"Zeta\" \"installdir\" \"Z\" \"StateFlags\" \"4\" }")
        try write(apps.appendingPathComponent("appmanifest_10.acf"), "\"AppState\" { \"appid\" \"10\" \"name\" \"alpha\" \"installdir\" \"A\" \"StateFlags\" \"4\" }")
        try write(apps.appendingPathComponent("appmanifest_11.acf"), "\"AppState\" { \"appid\" \"11\" \"installdir\" \"../escape\" }")
        try write(apps.appendingPathComponent("libraryfolders.vdf"),
                  "\"libraryfolders\" { \"0\" { \"path\" \"C:\\\\Program Files (x86)\\\\Steam\" } \"1\" { \"path\" \"C:\\\\Other\\\\Lib\" } \"2\" { \"path\" \"D:\\\\Games\" } }")
        let other = drive.appendingPathComponent("Other/Lib/steamapps")
        try write(other.appendingPathComponent("appmanifest_30.acf"), "\"AppState\" { \"appid\" \"30\" \"name\" \"Mid\" \"installdir\" \"M\" \"StateFlags\" \"4\" }")
        try write(other.appendingPathComponent("appmanifest_10.acf"), "\"AppState\" { \"appid\" \"10\" \"name\" \"dup\" \"installdir\" \"A\" \"StateFlags\" \"4\" }")
        let found = MadeiraDock.games(drive: drive)
        require(found.map(\.id) == [10, 30, 20], "games from both C: libraries, sorted by name, invalid and duplicate skipped (\(found.map(\.id)))")
        require(found.first { $0.id == 30 }!.library == "Other/Lib/steamapps", "a game keeps its own library")

        // Shared depots: an app that only lends depots to another install has nothing to
        // start and is left out; one that lends depots but has its own installed stays.
        let sharedDrive = drive.deletingLastPathComponent().appendingPathComponent("shared/drive_c")
        let sharedApps = sharedDrive.appendingPathComponent("Program Files (x86)/Steam/steamapps")
        try write(sharedApps.appendingPathComponent("appmanifest_40.acf"),
                  "\"AppState\" { \"appid\" \"40\" \"name\" \"Episode\" \"installdir\" \"E\" \"StateFlags\" \"4\" " +
                  "\"InstalledDepots\" { \"401\" { \"manifest\" \"1\" } } \"SharedDepots\" { \"501\" \"50\" \"601\" \"60\" } }")
        try write(sharedApps.appendingPathComponent("appmanifest_50.acf"),
                  "\"AppState\" { \"appid\" \"50\" \"name\" \"Lender\" \"installdir\" \"L\" \"StateFlags\" \"4\" " +
                  "\"InstalledDepots\" { \"501\" { \"manifest\" \"2\" } } }")
        try write(sharedApps.appendingPathComponent("appmanifest_60.acf"),
                  "\"AppState\" { \"appid\" \"60\" \"name\" \"Base\" \"installdir\" \"B\" \"StateFlags\" \"4\" " +
                  "\"InstalledDepots\" { \"601\" { \"manifest\" \"3\" } \"602\" { \"manifest\" \"4\" } } }")
        let sharedFound = MadeiraDock.games(drive: sharedDrive).map(\.id)
        require(sharedFound == [60, 40], "a lend-only owner is left out, a base game with its own depots stays (\(sharedFound))")

        // Validation.
        let alpha = found[0]
        func refused(_ run: () throws -> Void, _ text: String) -> Bool {
            do { try run(); return false } catch { return (error as? DockError)?.errorDescription?.contains(text) == true }
        }
        require(refused({ try MadeiraDock.validate(alpha, drive: drive, bundled: false) }, "built without BCD Dock"), "no built host: refused")
        require(refused({ try MadeiraDock.validate(alpha, drive: drive, bundled: true) }, "client files"), "no client DLL: refused")
        try write(drive.appendingPathComponent("Program Files (x86)/Steam/steamclient64.dll"), "MZ")
        require(refused({ try MadeiraDock.validate(alpha, drive: drive, bundled: true) }, "fully installed"), "missing game folder: refused")
        try FileManager.default.createDirectory(at: apps.appendingPathComponent("common/A"), withIntermediateDirectories: true)
        require((try? MadeiraDock.validate(alpha, drive: drive, bundled: true)) != nil, "installed game with client: accepted")
        // Night round 2026-11-11 (A1 S7): a client build the host does not support is refused before the start, with its fingerprint's words.
        require(refused({ try MadeiraDock.validate(alpha, drive: drive, bundled: true, clientStatus: { _ in .unsupported(sha: String(repeating: "a", count: 64)) }) },
                        "unsupported client build aaaaaaaaaaaa"), "an unsupported client build: refused before the start")
        require((try? MadeiraDock.validate(alpha, drive: drive, bundled: true, clientStatus: { _ in .supported })) != nil, "a supported client build: accepted")
        require(refused({ try MadeiraDock.validate(alpha, drive: drive, bundled: true, clientStatus: { _ in .missing }) }, "client files"), "a missing client: refused as before")
        require(refused({ try MadeiraDock.validate(updating, drive: drive, bundled: true) }, "fully installed"), "a game whose folder is absent is refused")

        // Transfer envelope (synthetic account 1 SteamID).
        let steamID: UInt64 = 76561197960265729
        let data = try MadeiraDock.envelope(account: "fixture", token: "a.b-c_d", steamID: steamID, appID: 10)
        var expected = Data("MDOCK001".utf8)
        for i in 0..<8 { expected.append(UInt8(truncatingIfNeeded: steamID >> (i * 8))) }
        expected += Data([10, 0, 0, 0, 7, 0, 7, 0]) + Data("fixture".utf8) + Data("a.b-c_d".utf8)
        require(data == expected, "MDOCK001 layout: SteamID, App ID, lengths, account, token")
        for (label, run) in [("empty account", { _ = try MadeiraDock.envelope(account: "", token: "t", steamID: steamID, appID: 1) }),
                             ("space in account", { _ = try MadeiraDock.envelope(account: "a b", token: "t", steamID: steamID, appID: 1) }),
                             ("token character", { _ = try MadeiraDock.envelope(account: "a", token: "t/", steamID: steamID, appID: 1) }),
                             ("oversized token", { _ = try MadeiraDock.envelope(account: "a", token: String(repeating: "t", count: 8193), steamID: steamID, appID: 1) }),
                             ("non-individual SteamID", { _ = try MadeiraDock.envelope(account: "a", token: "t", steamID: 1, appID: 1) }),
                             ("App ID 0", { _ = try MadeiraDock.envelope(account: "a", token: "t", steamID: steamID, appID: 0) })] as [(String, () throws -> Void)] {
            require((try? run()) == nil, "envelope refuses \(label)")
        }
        require((try? MadeiraDock.subject(jwt(#"{"sub":"76561197960265729"}"#))) == steamID, "JWT subject selects the account")
        require((try? MadeiraDock.subject("opaque")) == nil && (try? MadeiraDock.subject(jwt(#"{"sub":"x"}"#))) == nil, "no usable subject: refused")

        // Host environment and launch.
        MadeiraDock.configure(alpha, launchOption: 7)
        require(env("MADEIRA_STEAM_HOST_LAUNCH_OPTION") == "7", "the original launch entry key reaches the host")
        MadeiraDock.configure(alpha, launchOption: 0)
        require(env("MADEIRA_STEAM_HOST_LAUNCH_OPTION") == "0", "a later launch replaces the previous option")
        setenv("MADEIRA_STEAM_HOST_ACCOUNT", "stale", 1); setenv("MADEIRA_STEAM_HOST_STEAMID", "1", 1)
        MadeiraDock.configure(game)
        require(["MADEIRA_STEAM_HOST_PROBE", "MADEIRA_STEAM_HOST_SESSION", "MADEIRA_STEAM_HOST_LOGIN", "MADEIRA_STEAM_HOST_LAUNCH"].allSatisfy { env($0) == "1" }, "host gates on")
        require(env("MADEIRA_STEAM_HOST_APPID") == "4000" && env("MADEIRA_STEAM_HOST_CLIENT_DIR") == "C:\\Program Files (x86)\\Steam" &&
                env("MADEIRA_STEAM_HOST_EXPECTED_INSTALL") == game.windowsInstallPath && env("MADEIRA_STEAM_HOST_LOG") == "C:\\madeira-dock.txt", "host inputs")
        require(env("MADEIRA_STEAM_HOST_ACCOUNT") == nil && env("MADEIRA_STEAM_HOST_STEAMID") == nil, "the cached-account test path is never selected")
        require(env("MADEIRA_STEAM_HOST_CEG") == "1", "custom executables: Dock asks the client to prepare them")
        setenv("MADEIRA_DOCK_CEG", "0", 1); MadeiraDock.configure(game)
        require(env("MADEIRA_STEAM_HOST_CEG") == nil, "MADEIRA_DOCK_CEG=0 never asks")
        unsetenv("MADEIRA_DOCK_CEG"); MadeiraDock.configure(alpha)
        require(env("MADEIRA_STEAM_HOST_CEG") == nil, "no custom executables: not asked")
        require(env("MADEIRA_JIT_IMAGE_RETIRE") == "1", "a Dock launch turns the engine's image-retire switch on")
        unsetenv("MADEIRA_JIT_IMAGE_RETIRE"); setenv("MADEIRA_DOCK_IMAGE_RETIRE", "0", 1); MadeiraDock.configure(alpha)
        require(env("MADEIRA_JIT_IMAGE_RETIRE") == nil, "MADEIRA_DOCK_IMAGE_RETIRE=0 leaves image retire off")
        unsetenv("MADEIRA_DOCK_IMAGE_RETIRE")
        require(env("MADEIRA_IMAGE_MAP_GUARD") == "1", "a Dock launch turns Wine's image-map guard on")
        unsetenv("MADEIRA_IMAGE_MAP_GUARD"); setenv("MADEIRA_DOCK_IMAGE_MAP_GUARD", "0", 1); MadeiraDock.configure(alpha)
        require(env("MADEIRA_IMAGE_MAP_GUARD") == nil, "MADEIRA_DOCK_IMAGE_MAP_GUARD=0 leaves the image-map guard off")
        unsetenv("MADEIRA_DOCK_IMAGE_MAP_GUARD")
        require(MadeiraDock.launchArguments(width: 1280, height: 720) == "/desktop=madeira,1280x720 C:\\windows\\system32\\dockhost.exe", "explorer desktop runs the host")
        require(!MadeiraDock.launchArguments(width: 1280, height: 720).contains("\""), "no quotes: MADEIRA_ARGS is split at spaces and passed on as is")
        require(!MadeiraDock.executable.contains(" "), "the host path has no spaces")
        // Night round 2026-11-11 (T1 S7; Counter-Strike 2 G7B80A): the install record's numbers for the log of an update refusal
        let acf = "\"AppState\"\n{\n\t\"appid\"\t\t\"730\"\n\t\"StateFlags\"\t\t\"6\"\n\t\"buildid\"\t\t\"100\"\n\t\"TargetBuildID\"\t\t\"200\"\n\t\"LastUpdated\"\t\t\"1700000000\"\n\t\"SizeOnDisk\"\t\t\"123456789\"\n\t\"BytesToDownload\"\t\t\"0\"\n}\n"
        require(MadeiraDock.appStateLine(manifest: Data(acf.utf8), downloading: true)
                == "[dock-app-state] StateFlags=6 buildid=100 TargetBuildID=200 LastUpdated=1700000000 SizeOnDisk=123456789 BytesToDownload=0 BytesDownloaded=- downloading=1",
                "the install record's numbers (a missing one is a dash) and the downloading folder, no path")
        require(MadeiraDock.appStateLine(manifest: Data("not a record".utf8), downloading: false) == nil, "an unreadable record: no line")
        // Night round 2026-11-11 (D S2; Prison Architect KQ3E87, Hearts of Iron IV QZB4QB): Paradox's launcher stub as the launch option's program
        require(MadeiraDock.isParadoxLauncher(executable: "Launcher\\dowser.exe") && MadeiraDock.isParadoxLauncher(executable: "launcher/DOWSER.EXE") && MadeiraDock.isParadoxLauncher(executable: "dowser.exe"),
                "dowser.exe, whatever the folder separator and case, is Paradox's launcher stub")
        require(!MadeiraDock.isParadoxLauncher(executable: "PrisonArchitect.exe") && !MadeiraDock.isParadoxLauncher(executable: "tools\\mydowser.exe")
                && !MadeiraDock.isParadoxLauncher(executable: "dowser.exe.bat") && !MadeiraDock.isParadoxLauncher(executable: ""), "the game's own program, a lookalike name and an empty path are not")
        require(MadeiraDock.launchArguments(width: 1280, height: 720, installers: "C:\\i.cmd") ==
                "/desktop=madeira,1280x720 C:\\windows\\system32\\cmd.exe /c call C:\\i.cmd & C:\\windows\\system32\\dockhost.exe",
                "with one-time installs: cmd.exe runs them, then the host, in the same session")
        require(MadeiraDock.handoffGuestPath(URL(fileURLWithPath: "/var/x/launch.auth")) == "\\\\?\\unix\\var\\x\\launch.auth", "transfer path through Wine's Unix namespace")

        if failures > 0 { print("FAILURES: \(failures)"); exit(1) }
        print("PASS: all Dock contract Swift checks")
    }
}
'''
with tempfile.TemporaryDirectory(prefix='madeira-dock-contract-') as tmp:
    tmp = Path(tmp)
    (tmp / 'stubs.swift').write_text(stubs + head)
    (tmp / 'dock.swift').write_text(('import Foundation\n#if canImport(Glibc)\nimport Glibc\n#else\nimport Darwin\n#endif\n'
        '#if canImport(Network)\nimport Network\n#else\n'
        '/* Linux: no Network framework; DockOffline only needs these names. */\n'
        'final class NWPathMonitor { struct Path { enum Status { case satisfied, unsatisfied, requiresConnection }; '
        'var status = Status.satisfied }; var currentPath = Path(); func start(queue: DispatchQueue) {} }\n#endif\n') + body)
    (tmp / 'checks.swift').write_text(checks)
    exe = tmp / 'check'
    build = subprocess.run([SWIFTC, '-parse-as-library', '-swift-version', '5', '-sanitize=address', '-o', str(exe),
                            str(tmp / 'stubs.swift'), str(tmp / 'dock.swift'), str(tmp / 'checks.swift'), str(app / 'SteamKeyValues.swift')])
    require(build.returncode == 0, 'production Dock Swift compiles on the host')
    if build.returncode == 0:
        run = subprocess.run([str(exe)], env=dict(os.environ, ASAN_OPTIONS='detect_leaks=0'))
        require(run.returncode == 0, 'Dock contract checks pass under AddressSanitizer')

if failures:
    print(f'FAILURES: {failures}')
    sys.exit(1)
print('PASS: all Dock contract checks')
