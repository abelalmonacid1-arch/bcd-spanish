#!/usr/bin/env python3
# Portions copyright 2026 Russell Barton: code taken from https://github.com/thebcd69/bcd-games (pull request #46 by rbarton124)
# under GPL-3.0-or-later with the Madeira Converter Exception and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
# Modified by BCD on 2026-12-03 to exercise the shared configuration parser in the launch harness.
"""Library front end: launch profiles, controller navigation and the session
exit report.

Run from anywhere; needs `swift` and `cc` on PATH.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
lib = (root / 'app/Madeira/Library.swift').read_text()
display = (root / 'app/Madeira/GuestDisplay.swift').read_text()
bridge = (root / 'app/Madeira/WineProcessBridge.m').read_text()
fps = (root / 'app/Madeira/ProMotionIntent.swift').read_text()
config = (root / 'app/Madeira/MadeiraConfig.swift').read_text()
failures = []


def block(text, header):
    p = text.index(header)
    a = text.index('{', p)
    n, b = 1, a + 1
    while n:
        n += (text[b] == '{') - (text[b] == '}')
        b += 1
    return text[p:b]


swift = r'''
import Foundation
#if canImport(CoreGraphics)
import CoreGraphics   // CGRect.width and friends: Foundation alone no longer re-exports them on macOS (Swift 6.4)
#endif
#if canImport(Combine)
import Combine
#else
// Linux hosts: just enough of Combine for LibraryController.
protocol ObservableObject: AnyObject {}
@propertyWrapper struct Published<Value> { var wrappedValue: Value; init(wrappedValue: Value) { self.wrappedValue = wrappedValue } }
final class AnyCancellable { init() {} }
final class PassthroughSubject<Output, Failure: Error> {
    private var receivers: [(Output) -> Void] = []
    func send(_ value: Output) { receivers.forEach { $0(value) } }
    func sink(receiveValue: @escaping (Output) -> Void) -> AnyCancellable { receivers.append(receiveValue); return AnyCancellable() }
}
#endif
// round 630 (agent T1 S26): the [fex-preset] line of the game's lines (BCDGameSetupTables.swift); no preset here.
enum BCDFEXPresets { static func current(_ values: [String: String]) -> String { "" } }
enum MadeiraConfig {
    static var values: [String: String] = [:]   // stands in for bcd.cfg
    static var gameValues: [String: String] = [:]
    static func flag(_ name: String, fallback: Bool = true) -> Bool { fallback }
    static func get(_ key: String) -> String? { values[key] }
    static func gameValue(_ key: String) -> String? { gameValues[key] }
''' + block(config, '    static func parse(_ text: String) -> [String: String] {') + '\n' + block(
    config, '    private static func assignment(_ raw: Substring) -> (key: String, value: String)? {') + r'''
    static func bool(_ key: String, default dflt: Bool = false) -> Bool { values[key].map { ["1", "on", "true", "yes"].contains($0) } ?? dflt }
    @discardableResult static func set(_ key: String, _ value: String?) -> Bool { values[key] = value; return true }
    static var game: String?   // stands in for the file MADEIRA_CFG_GAME names
    @discardableResult static func applyGame(_ text: String?) throws -> [String: String] { game = text; return [:] }
}
final class LogStore { static let shared = LogStore(); var lines: [String] = []; func log(_ s: String) { lines.append(s) } }
var published: (Int32, Int32) = (0, 0)
func winios_display_mode_changed(_ w: Int32, _ h: Int32) { published = (w, h) }
var vsync: Int32 = -1
func madeira_set_vsync_locked(_ mode: Int32) { vsync = mode }
enum ProMotionIntent {
    static var has30Cap = true
    static var has40Cap = true
    static var panelMaxFPS = 120   // round 626 (agent H S2): sessionHz below reads it
''' + block(fps, '    static func supportedMode(_ mode: Int) -> Int32 {') + "\n" + block(fps, '    static func sessionHz(for mode: Int32) -> Int {') + r'''
}
struct TouchControl: Codable, Equatable { var nx = 0.5 }
enum ControlAction: Codable, Equatable, Hashable { case none }   // LibraryEntry.controllerBinds
enum GamepadInput { static let keyboardMouseAvailable = true }   // LibraryEntry's per-game DirectInput choice
enum LibraryError: LocalizedError { case message(String) }
enum BCDGraphicsDefaults { @discardableResult static func applyD3D9X64(for entry: LibraryEntry) -> String? { nil } }   // round 602: the game folder's graphics default (its own host check: check-d3d9-x64-default.py)
enum BCDMenuChord: String { case backStart, holdStart, holdGuide }   // round 604 (BCDSessionFeel.swift): the in-game menu's controller chord
enum BCDChordSetting { static var mode: BCDMenuChord = .backStart }
struct BCDChordTracker { mutating func update(buttons: UInt16, now: Double, mode: BCDMenuChord) -> Bool { false }; mutating func reset() {} }
enum BCDGameSetup { static func prepare(_ entry: LibraryEntry) {} }   // round 604 (BCDGameSetup/BCDGameSetupLaunch.swift): its own checks
struct BCDHUDSetup: Codable, Equatable {}   // round 603 (BCDHUDCore.swift): LibraryEntry.hud; its own checks (check-bcd-hud)
func env(_ name: String) -> String? { getenv(name).map { String(cString: $0) } }
'''
entry = block(lib, 'struct LibraryEntry: Codable, Identifiable')
swift += entry.replace(block(entry, 'static var hostDrive: URL {'),
                       'static var hostDrive: URL { URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true) }') + '\n'
swift += block(lib, 'enum SyncEngine: String, CaseIterable, Identifiable') + '\n'
swift += '\n'.join(l for l in display.splitlines() if not l.startswith('import ')) + '\n'
swift += block(lib, 'final class LibraryController: ObservableObject, @unchecked Sendable') + '\n'
swift += block(lib, 'enum LaunchArgumentText {') + '\n'
swift += block(lib, 'enum GameConfigNotes {') + '\n'   # night round 2026-11-11 (A5 S1): configureLaunch logs a note per pasted line without a key   # round 632: configureLaunch exports MADEIRA_ARGS through it (check-launch-argument-text.py)
swift += r'''
var failed = 0
func expect(_ cond: Bool, _ what: String) { print((cond ? "PASS: " : "FAIL: ") + what); if !cond { failed += 1 } }

// Desktop entry: services in a virtual desktop of the chosen size.
var desk = LibraryEntry.desktopEntry
desk.resolution = "1280x720"
expect(desk.launchArguments == "/desktop=shell,1280x720 C:\\windows\\system32\\services.exe", "desktop arguments")
desk.configureLaunch()
expect(env("MADEIRA_EXE") == "explorer.exe" && env("MADEIRA_DESKTOP") == "1", "desktop starts explorer in desktop mode")
expect(env("BCD_GAME_FOLDER") == nil, "pool-fg: the Desktop entry publishes no game folder")
expect(env("MADEIRA_SCREEN_W") == "1280" && env("MADEIRA_SCREEN_H") == "720", "desktop size exported")
expect(published == (1280, 720), "desktop size published to the display shim")

// A direct game: its Windows path and arguments; no desktop state left over.
var game = LibraryEntry(title: "Game", relativePath: "Games/Some Game/bin/game.exe", bits: 32)
game.arguments = "-windowed \"-name=a b\""
game.configureLaunch()
expect(env("MADEIRA_EXE") == "C:\\Games\\Some Game\\bin\\game.exe", "direct executable path")
expect(env("MADEIRA_ARGS") == "-windowed \"-name=a b\"", "direct arguments verbatim")
expect(env("MADEIRA_DESKTOP") == nil, "desktop state cleared")
expect(env("BCD_GAME_FOLDER") == "C:\\Games\\Some Game\\bin", "pool-fg: the program's own folder is the game's")
// Every entry's Resolution becomes the session's virtual monitor.
expect(game.resolution == "1280x720", "new entries default to 1280x720 on an 11-inch iPad")
expect(env("MADEIRA_SCREEN_W") == "1280" && env("MADEIRA_SCREEN_H") == "720" && env("MADEIRA_SCREEN_SRC") == "knob",
       "a direct game's resolution is exported as the session default")
game.resolution = "1560x720"; game.configureLaunch()
expect(env("MADEIRA_SCREEN_W") == "1560" && env("MADEIRA_SCREEN_H") == "720" && published == (1560, 720),
       "a screen-shape resolution is exported and published")
expect((try? game.validate()) != nil, "a screen-shape resolution validates")
game.resolution = "1280x720"; game.configureLaunch()

// A Steam game: Madeira Dock sets what starts, so its profile leaves MADEIRA_EXE alone...
var steamGame = LibraryEntry(title: "Steam game", relativePath: "Program Files (x86)/Steam/steamapps/common/Some Game", bits: 0)
steamGame.steamAppID = 4242
setenv("MADEIRA_EXE", "set-by-dock", 1); setenv("MADEIRA_STEAM_APPID", "1", 1); setenv("BCD_GAME_FOLDER", "set-by-dock", 1)
steamGame.configureLaunch()
expect(env("BCD_GAME_FOLDER") == "set-by-dock", "pool-fg: a Dock start's folder is MadeiraDock.configure's")
expect(env("MADEIRA_EXE") == "set-by-dock" && env("MADEIRA_STEAM_APPID") == nil, "Madeira Dock (the default): the profile sets nothing that starts")
// ...and "Start with: The game" starts the game's own program, with the game's own Steam identity.
steamGame.steamStart = "game"; steamGame.steamProgram = "bin/game.exe"; steamGame.steamProgramArguments = "-dx11 \"-name=a b\""
steamGame.steamProgramFolder = "data"
expect((try? steamGame.validate()) != nil, "a direct Steam start validates")
steamGame.configureLaunch()
let steamFolder = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Some Game"
expect(env("MADEIRA_EXE") == steamFolder + "\\bin\\game.exe", "The game: its program")
expect(env("MADEIRA_ARGS") == "-dx11 \"-name=a b\"", "The game: Steam's arguments verbatim")
expect(env("MADEIRA_STEAM_APPID") == "4242" && env("MADEIRA_STEAM_APPPATH") == steamFolder,
       "The game: its own App ID and install folder for the bridge")
expect(env("MADEIRA_WORKDIR") == steamFolder + "\\data", "The game: Steam's working folder")
expect(env("BCD_GAME_FOLDER") == steamFolder, "pool-fg: The game's folder is its install folder, not its program's")
steamGame.steamProgramFolder = ""; steamGame.configureLaunch()
expect(env("MADEIRA_WORKDIR") == steamFolder, "working folder \"\": the install folder")
steamGame.steamProgramFolder = nil; steamGame.configureLaunch()
expect(env("MADEIRA_WORKDIR") == nil, "no working folder: the program's own (the bridge's default)")
expect(steamGame.windowsPath == steamFolder &&
       steamGame.launchRelativePath == "Program Files (x86)/Steam/steamapps/common/Some Game/bin/game.exe",
       "the entry keeps its install folder; only the launch path names the program")
steamGame.steamProgram = nil; steamGame.configureLaunch()
expect(env("MADEIRA_EXE") == steamFolder, "no program: the folder (ContentView refuses it first)")
game.configureLaunch()
expect(env("MADEIRA_STEAM_APPID") == nil && env("MADEIRA_STEAM_APPPATH") == nil && env("MADEIRA_WORKDIR") == nil,
       "any other launch clears the direct start's identity and folder")

// Engine switches: only x87 precision, and only when chosen (FEX's default otherwise).
expect(!game.reducedX87, "reduced-precision x87 is off for new entries")
setenv("FEX_X87REDUCEDPRECISION", "1", 1)
game.applyEnvironment()
expect(env("FEX_X87REDUCEDPRECISION") == nil, "x87: nothing exported unless chosen")
expect(env("MADEIRA_CPU_COUNT") == nil && env("DXMT_D9_ANISO_LIMIT") == nil, "no other engine switches are exported")
expect(env("MADEIRA_FASTSYNC") == "auto" && env("MADEIRA_FASTSYNC_SEM") == nil,
       "no sync keys (Fastsync, the default): fastsync exported, semaphore waits left to bcd.cfg")
expect(LogStore.shared.lines.last == "[display-shape] resolution=1280x720 mode=fit", "the profile's display shape is logged")
// Fastsync's per-game switches: exported only when Settings chose Fastsync.
MadeiraConfig.values = ["inproc-sync": "0"]
unsetenv("MADEIRA_FASTSYNC"); unsetenv("MADEIRA_FASTSYNC_SEM"); game.applyEnvironment()
expect(env("MADEIRA_FASTSYNC") == nil && env("MADEIRA_FASTSYNC_SEM") == nil, "Wine standard sync: no fastsync switches")
MadeiraConfig.values = ["inproc-sync": "0", "env.MADEIRA_FASTSYNC": "auto"]
game.applyEnvironment()
expect(env("MADEIRA_FASTSYNC") == "auto" && env("MADEIRA_FASTSYNC_SEM") == nil,
       "Fastsync: fast synchronization on by default (the chosen mode), semaphore waits left to bcd.cfg")
game.fastSync = false; game.semaphoreFastPath = true; game.applyEnvironment()
expect(env("MADEIRA_FASTSYNC") == "0" && env("MADEIRA_FASTSYNC_SEM") == "1", "Fastsync: the game's own switches are exported")
MadeiraConfig.values = ["inproc-sync": "1", "env.MADEIRA_FASTSYNC": "auto"]
unsetenv("MADEIRA_FASTSYNC"); unsetenv("MADEIRA_FASTSYNC_SEM"); game.applyEnvironment()
expect(env("MADEIRA_FASTSYNC") == nil && env("MADEIRA_FASTSYNC_SEM") == nil, "Madsync on: the game's fastsync switches are not exported")
MadeiraConfig.values = [:]; game.fastSync = nil; game.semaphoreFastPath = nil
game.reducedX87 = true; game.applyEnvironment()
expect(env("FEX_X87REDUCEDPRECISION") == "1", "reduced x87 exported when chosen")
game.reducedX87 = false
// This game's own config lines: handed over at every launch, nil when there are none.
game.config = "fence-chain = 6"; game.applyEnvironment()
expect(MadeiraConfig.game == "fence-chain = 6", "the game's own config is applied at launch")
game.config = nil; game.applyEnvironment()
expect(MadeiraConfig.game == nil, "a game without its own config clears the previous one")
game.metalFXUpscale = 1.5; game.config = "metalfx-upscale = 2"; game.applyEnvironment()
expect(MadeiraConfig.game == "metalfx-upscale = 1.5\nmetalfx-upscale = 2", "MetalFX upscaling comes first, so the game's own line wins")
game.metalFXUpscale = nil; game.config = nil
// FPS limit: 30 needs DXMT's 30 FPS cap; without it a saved 30 runs as 60.
game.fpsMode = 3; game.applyEnvironment()
expect(vsync == 3, "30 FPS applied when DXMT has the cap")
ProMotionIntent.has30Cap = false; game.applyEnvironment()
expect(vsync == 1, "a saved 30 FPS runs as 60 without DXMT's 30 FPS cap")
ProMotionIntent.has30Cap = true
// 40 needs DXMT's 40 FPS cap and a 120 Hz panel; without them a saved 40 runs as 60.
game.fpsMode = 4; game.applyEnvironment()
expect(vsync == 4, "40 FPS applied when it is offered")
expect((try? game.validate()) != nil, "a 40 FPS profile validates")
ProMotionIntent.has40Cap = false; game.applyEnvironment()
expect(vsync == 1, "a saved 40 FPS runs as 60 without the 40 FPS cap")
ProMotionIntent.has40Cap = true; game.fpsMode = 1; game.applyEnvironment()
expect(vsync == 1, "60 FPS applied")
// "XInput and DirectInput": MADEIRA_DINPUT_PAD for that game's launch only; the
// next launch without the choice clears it unless bcd.cfg sets it.
game.controllerMode = "dinput"; game.applyEnvironment()
expect(env("MADEIRA_DINPUT_PAD") == "1", "the DirectInput choice exports MADEIRA_DINPUT_PAD=1")
game.controllerMode = nil; game.applyEnvironment()
expect(env("MADEIRA_DINPUT_PAD") == nil, "a game without the choice does not inherit MADEIRA_DINPUT_PAD")
game.controllerMode = "keys"; game.applyEnvironment()
expect(env("MADEIRA_DINPUT_PAD") == nil, "keyboard-and-mouse mode exports no DirectInput pad")
setenv("MADEIRA_DINPUT_PAD", "1", 1); MadeiraConfig.values["env.MADEIRA_DINPUT_PAD"] = "1"
game.controllerMode = nil; game.applyEnvironment()
expect(env("MADEIRA_DINPUT_PAD") == "1", "bcd.cfg's own MADEIRA_DINPUT_PAD is left alone")
MadeiraConfig.values["env.MADEIRA_DINPUT_PAD"] = nil; unsetenv("MADEIRA_DINPUT_PAD")
// Library files written before the controller choices decode with none.
let older = #"{"id":"6F9619FF-8B86-D011-B42D-00C04FC964FF","title":"Old","relativePath":"a/b.exe","bits":64,"arguments":"","resolution":"944x656","fpsMode":1,"reducedX87":false,"liveLogs":false,"performance":false,"touchControls":false}"#
let decodedOld = try? JSONDecoder().decode(LibraryEntry.self, from: Data(older.utf8))
expect(decodedOld != nil && decodedOld?.controllerMode == nil && decodedOld?.controllerBinds == nil && decodedOld?.padMouseVertical == nil
       && decodedOld?.launchMode == nil, "an entry without controller or ml1163 keys decodes")

// Validation.
expect((try? game.validate()) != nil, "a normal profile validates")
var bad = game; bad.arguments = "\"unbalanced"
expect((try? bad.validate()) == nil, "unbalanced quotes refused")
bad = game; bad.arguments = (0..<65).map { "a\($0)" }.joined(separator: " ")
expect((try? bad.validate()) == nil, "more than 64 arguments refused")
bad = game; bad.resolution = "10x10"
expect((try? bad.validate()) == nil, "invalid size refused")
bad = game; bad.fpsMode = 7
expect((try? bad.validate()) == nil, "invalid frame limit refused")

// ml1163: a game's launch options (desktop or direct, .bat/.cmd, working
// folder, services batch).
game.configureLaunch()
expect(env("MADEIRA_WORKDIR") == nil, "a game started directly in its own folder: the bridge's default, nothing exported")
expect(game.launchMode == nil && game.servicesScript == nil, "new entries: no ml1163 options")
var inDesk = game; inDesk.launchMode = "desktop"; inDesk.arguments = "-windowed"
inDesk.configureLaunch()
expect(env("MADEIRA_EXE") == "explorer.exe" && env("MADEIRA_DESKTOP") == "1"
       && env("MADEIRA_ARGS") == "/desktop=shell,1280x720 \"C:\\Games\\Some Game\\bin\\game.exe\" -windowed",
       "desktop mode: explorer with the quoted exe and its arguments (\(env("MADEIRA_ARGS") ?? "nil"))")
inDesk.workingDirectory = "C:\\Games\\Some Game"; inDesk.configureLaunch()
expect(env("MADEIRA_WORKDIR") == "C:\\Games\\Some Game", "a chosen working folder is exported")
var bat = LibraryEntry(title: "Run", relativePath: "Games/Tool/run game.bat", bits: 0)
bat.resolution = "1280x720"; bat.arguments = "fast"
expect(bat.isBatch && LibraryEntry(title: "C", relativePath: "a/b.CMD", bits: 0).isBatch && !game.isBatch, ".bat and .cmd are batch files")
bat.configureLaunch()
expect(env("MADEIRA_EXE") == "C:\\windows\\system32\\cmd.exe" && env("MADEIRA_ARGS") == "/c \"C:\\Games\\Tool\\run game.bat\" fast"
       && env("MADEIRA_DESKTOP") == nil && env("MADEIRA_WORKDIR") == "C:\\Games\\Tool", "direct .bat: cmd.exe /c, in its folder")
bat.launchMode = "desktop"; bat.configureLaunch()
expect(env("MADEIRA_ARGS") == "/desktop=shell,1280x720 cmd /c \"C:\\Games\\Tool\\run game.bat\" fast", "desktop .bat: cmd /c inside the desktop")
// Round 630 (agent G1 S6; 4VHEPN, Q6Q7Q8): a batch path with ( ) & and the like is CALLed, or cmd.exe strips its quotes.
var batX86 = LibraryEntry(title: "MW4", relativePath: "Program Files (x86)/Steam/steamapps/common/CoD-MW4/!start_sp26.bat", bits: 0)
batX86.resolution = "1280x720"; batX86.arguments = "fast"
batX86.configureLaunch()
expect(env("MADEIRA_EXE") == "C:\\windows\\system32\\cmd.exe"
       && env("MADEIRA_ARGS") == "/c call \"C:\\Program Files (x86)\\Steam\\steamapps\\common\\CoD-MW4\\!start_sp26.bat\" fast",
       "direct .bat in a folder with parentheses: /c call \"path\" (\(env("MADEIRA_ARGS") ?? "nil"))")
batX86.launchMode = "desktop"; batX86.configureLaunch()
expect(env("MADEIRA_ARGS") == "/desktop=shell,1280x720 cmd /c call \"C:\\Program Files (x86)\\Steam\\steamapps\\common\\CoD-MW4\\!start_sp26.bat\" fast",
       "desktop .bat in a folder with parentheses: cmd /c call \"path\"")
var svc = inDesk; svc.startServices = true
let script = svc.servicesScript ?? ""
expect(script.hasPrefix("@echo off\r\n") && script.contains("start \"\" \"C:\\windows\\system32\\services.exe\"\r\n")
       && script.contains("cd /d \"C:\\Games\\Some Game\"\r\n")
       && script.hasSuffix("start \"\" \"C:\\Games\\Some Game\\bin\\game.exe\" -windowed\r\n"), "services batch: services, cd, start the game")
expect(svc.launchArguments == "/desktop=shell,1280x720 cmd /c \"C:\\bcd-games\\\(svc.id.uuidString).bat\"",
       "services: the desktop runs the batch, which carries the arguments")
// A local Rockstar batch is prepared after the effective profile is exported.
let servicesKey = "env.MADEIRA_ROCKSTAR_LOCAL_SERVICES"
var rockstar = LibraryEntry(title: "Local Rockstar", relativePath: "Games/Test/PlayGTAV.exe", bits: 64)
let batchURL = LibraryEntry.hostURL(ofWindowsPath: rockstar.servicesScriptPath)!
expect((try? rockstar.validate()) != nil && !FileManager.default.fileExists(atPath: batchURL.path),
       "initial local launch validation does not write a batch from a stale profile")
MadeiraConfig.gameValues = [servicesKey: "1"]
expect((try? rockstar.prepareServicesScript()) != nil, "a late services setting writes its batch")
rockstar.configureLaunch()
expect(env("MADEIRA_ARGS")?.contains(rockstar.servicesScriptPath) == true
       && (try? String(contentsOf: batchURL, encoding: .utf8))?.contains("services.exe") == true,
       "the effective command points to the batch that was written")
rockstar.config = servicesKey + " = 1"
MadeiraConfig.gameValues = [servicesKey: "0"]
expect(!rockstar.wantsRockstarServices, "the launch profile can explicitly turn off the entry setting")
MadeiraConfig.gameValues = [:]
expect(rockstar.wantsRockstarServices, "an entry setting applies when the launch profile has no override")
rockstar.startServices = false
expect(rockstar.servicesScript == nil, "the explicit entry switch still takes precedence")
rockstar.startServices = nil
try! FileManager.default.removeItem(at: batchURL)
try! FileManager.default.createDirectory(at: batchURL, withIntermediateDirectories: false)
expect((try? rockstar.prepareServicesScript()) == nil, "a failed batch write is reported before launch")
// Round 625 (owner's item 25): the EA app's and Battle.net's entries set Wine's PunkBuster stubs to start on demand, only when the key
// exists; a name outside [A-Za-z0-9_] is dropped; every other entry's batch is byte for byte what it was.
expect(svc.demandStartServices == nil && !script.contains("reg "), "no list: no reg line, the batch as before")
var quiet = svc; quiet.demandStartServices = ["PnkBstrA", "PnkBstrB", "bad name", "x&y"]
let quietScript = quiet.servicesScript ?? ""
let pnkA = "reg query \"HKLM\\System\\CurrentControlSet\\Services\\PnkBstrA\" >nul 2>&1 && reg add \"HKLM\\System\\CurrentControlSet\\Services\\PnkBstrA\" /v Start /t REG_DWORD /d 3 /f >nul\r\n"
let pnkB = pnkA.replacingOccurrences(of: "PnkBstrA", with: "PnkBstrB")
expect(quietScript.contains(pnkA) && quietScript.contains(pnkB) && !quietScript.contains("bad name") && !quietScript.contains("x&y")
       && quietScript.components(separatedBy: "reg add").count == 3
       && quietScript.range(of: pnkB)!.upperBound <= quietScript.range(of: "start \"\" \"C:\\windows\\system32\\services.exe\"")!.lowerBound
       && quietScript.replacingOccurrences(of: pnkA, with: "").replacingOccurrences(of: pnkB, with: "") == script,
       "the two stubs on demand before services.exe, nothing else changed (\(quietScript))")
var svcBat = bat; svcBat.startServices = true; svcBat.launchMode = nil
expect(svcBat.servicesScript?.hasSuffix("call \"C:\\Games\\Tool\\run game.bat\" fast\r\n") == true
       && svcBat.launchArguments == "/c \"C:\\bcd-games\\\(svcBat.id.uuidString).bat\"", "services + .bat: CALLed from the batch")
// cmd expands '%' in a batch file, and CALL expands its line once more.
var pct = svc; pct.title = "50%~ off"; pct.workingDirectory = "C:\\Games\\100% Juice"; pct.arguments = "-zoom=100%"
let pctScript = pct.servicesScript ?? ""
expect(pctScript.contains("rem Generated by BCD (ml1163) for 50%%~ off;") && pctScript.contains("cd /d \"C:\\Games\\100%% Juice\"\r\n")
       && pctScript.hasSuffix("start \"\" \"C:\\Games\\Some Game\\bin\\game.exe\" -zoom=100%%\r\n"), "services batch: every '%' doubled")
// The details page's command line: upstream's "<program> <arguments>" for a direct
// start, else what starts the program (explorer.exe, cmd.exe, the services batch).
var direct = game; direct.arguments = "-windowed"
expect(direct.commandPreview == "game.exe -windowed", "command line, direct: the program and its arguments (\(direct.commandPreview))")
expect(inDesk.commandPreview == "explorer.exe /desktop=shell,1280x720 \"C:\\Games\\Some Game\\bin\\game.exe\" -windowed",
       "command line, Wine desktop: explorer's whole command (\(inDesk.commandPreview))")
expect(bat.commandPreview == "explorer.exe /desktop=shell,1280x720 cmd /c \"C:\\Games\\Tool\\run game.bat\" fast"
       && svcBat.commandPreview.hasPrefix("cmd.exe /c \"C:\\bcd-games\\"), "command line: a batch file through cmd")
expect(svc.commandPreview.hasSuffix(".bat\"\n(the batch runs services.exe first, then game.exe -windowed)"),
       "command line, services batch: what the batch starts too (\(svc.commandPreview))")
var pctBat = svcBat; pctBat.arguments = "100%"
expect(pctBat.servicesScript?.hasSuffix("call \"C:\\Games\\Tool\\run game.bat\" 100%%%%\r\n") == true, "services + .bat: '%' doubled twice on the CALL line")
// Round 620 (94E642): cmd.exe decodes a batch file in the console code page, so a non-ASCII folder or program comes from
// two environment variables (Unicode in the session environment); an ASCII one is written into the batch as before.
var cjk = LibraryEntry(title: "DNF", relativePath: "DNF60A4/1\u{70B9}\u{51FB}.bat", bits: 0); cjk.startServices = true
let cjkScript = cjk.servicesScript ?? ""
expect(cjkScript.contains("cd /d \"%BCD_SERVICES_DIR%\"\r\n") && cjkScript.hasSuffix("call \"%BCD_SERVICES_TARGET%\"\r\n")
       && cjkScript.allSatisfy({ $0.isASCII }), "services + non-ASCII .bat: an all-ASCII batch that names the two variables (\(cjkScript))")
expect(cjk.servicesScriptEnvironment == ["BCD_SERVICES_DIR": "C:\\DNF60A4", "BCD_SERVICES_TARGET": "C:\\DNF60A4\\1\u{70B9}\u{51FB}.bat"],
       "services + non-ASCII: the folder and the program in the environment (\(String(describing: cjk.servicesScriptEnvironment)))")
expect(svc.servicesScriptEnvironment == nil && svcBat.servicesScriptEnvironment == nil && game.servicesScriptEnvironment == nil,
       "an ASCII folder and program, or no services batch: no variables, the batch as before")
var cjkPct = cjk; cjkPct.workingDirectory = nil; cjkPct.relativePath = "DNF60A4/100%\u{70B9}.bat"
expect(cjkPct.servicesScriptEnvironment == nil && (cjkPct.servicesScript ?? "").contains("100%%%%"),
       "a non-ASCII name with '%' keeps the written batch (a variable would expand again on CALL)")
var desktopSvc = LibraryEntry.desktopEntry; desktopSvc.startServices = true; desktopSvc.launchMode = "desktop"
expect(desktopSvc.servicesScript == nil && desktopSvc.launchArguments.hasSuffix(" C:\\windows\\system32\\services.exe"),
       "the Desktop entry ignores the game launch options")
desktopSvc.configureLaunch()
expect(env("MADEIRA_WORKDIR") == nil, "the Desktop entry keeps explorer's default directory")
inDesk.workingDirectory = nil; inDesk.configureLaunch()
expect(env("MADEIRA_WORKDIR") == "C:\\Games\\Some Game\\bin", "desktop mode: the program's own folder is exported (explorer's is elsewhere)")
// ml1163's options on Steam games: "The game" takes them; a Madeira Dock start does not.
var steamDesk = steamGame; steamDesk.steamProgram = "bin/game.exe"; steamDesk.steamProgramFolder = nil; steamDesk.launchMode = "desktop"
steamDesk.configureLaunch()
expect(env("MADEIRA_EXE") == "explorer.exe" && env("MADEIRA_DESKTOP") == "1"
       && env("MADEIRA_ARGS") == "/desktop=shell,\(steamDesk.resolution) \"" + steamFolder + "\\bin\\game.exe\" -dx11 \"-name=a b\""
       && env("MADEIRA_WORKDIR") == steamFolder + "\\bin" && env("MADEIRA_STEAM_APPID") == "4242",
       "The game in the Wine desktop: its program, Steam's arguments, its folder, its identity (\(env("MADEIRA_ARGS") ?? "nil"))")
var steamDock = steamGame; steamDock.steamStart = nil; steamDock.launchMode = "desktop"; steamDock.startServices = true
steamDock.workingDirectory = "D:\\nowhere"
expect(!steamDock.usesLaunchOptions && !steamDock.runsInDesktop && steamDock.servicesScript == nil
       && (try? steamDock.validate()) != nil, "a Madeira Dock start ignores the ml1163 launch options")
bad = game; bad.launchMode = "sideways"
expect((try? bad.validate()) == nil, "an unknown launch mode is refused")
bad = game; bad.workingDirectory = "D:\\Games"
expect((try? bad.validate()) == nil, "a working folder off drive C: is refused")
bad = game; bad.workingDirectory = "C:\\madeira-no-such-folder-\(UUID().uuidString)"
expect((try? bad.validate()) == nil, "a missing working folder is refused")

// Library files: unknown keys (fields a newer or older build wrote) are ignored.
let json = """
{"id":"AF046C35-C32A-497B-92BC-0BBD14F8CB62","title":"T","relativePath":"a/b.exe","bits":64,"arguments":"",
 "resolution":"1024x768","fpsMode":3,"reducedX87":true,"fastSync":true,"liveLogs":false,"performance":false,
 "touchControls":true,"someNewerKey":42,"display":"fit","cpuCount":2}
"""
let decoded = try? JSONDecoder().decode(LibraryEntry.self, from: Data(json.utf8))
expect(decoded?.fpsMode == 3 && decoded?.reducedX87 == true && decoded?.touchControls == true,
       "decodes a file with unknown keys (including the fork's cpuCount and fastSync)")
expect(decoded?.displayMode == .fit && decoded?.controlOpacity == nil, "older files: Fit, default controls")
expect(decoded?.launchMode == nil && decoded?.workingDirectory == nil && decoded?.startServices == nil,
       "older files: no ml1163 launch options (a direct start in the program's folder)")
// Written by the fork's app: display mode, control opacity/size (anisotropy is ignored).
let fork = """
{"id":"AF046C35-C32A-497B-92BC-0BBD14F8CB63","title":"T","relativePath":"a/b.exe","bits":32,"arguments":"",
 "resolution":"1560x720","display":"aspect","fpsMode":1,"reducedX87":true,"fastSync":true,"liveLogs":false,
 "performance":false,"touchControls":false,"controlOpacity":0.4,"controlSize":1.5,"anisotropyLimit":4,"extendedModes":false}
"""
let forked = try? JSONDecoder().decode(LibraryEntry.self, from: Data(fork.utf8))
expect(forked?.displayMode == .aspect && forked?.resolution == "1560x720", "display mode and resolution decode")
expect(forked?.controlOpacity == 0.4 && forked?.controlSize == 1.5, "control opacity and size decode")
expect(forked?.controlLayout == nil, "older files: no remembered controller layout")
var picked = forked!; picked.controlLayout = "builtin.xbox"
let pickedBack = (try? JSONEncoder().encode(picked)).flatMap { try? JSONDecoder().decode(LibraryEntry.self, from: $0) }
expect(pickedBack?.controlLayout == "builtin.xbox", "a game remembers its controller layout")
var odd = forked!; odd.display = "sideways"
expect(odd.displayMode == .fit, "an unknown display mode falls back to Fit")
let saved = try? JSONEncoder().encode(forked!)
let again = saved.flatMap { try? JSONDecoder().decode(LibraryEntry.self, from: $0) }
expect(again?.display == "aspect" && again?.controlSize == 1.5, "the profile encodes its display and control choices")

// Layout: the presented rect and the touch mapping for each mode.
let guest = CGSize(width: 1280, height: 720), view = CGRect(x: 0, y: 0, width: 844, height: 390)
func near(_ a: CGFloat, _ b: CGFloat) -> Bool { abs(a - b) < 0.5 }
let fit = GameSurfaceLayout.rect(guest: guest, bounds: view, mode: .fit)
expect(near(fit.height, 390) && near(fit.width, 693.3) && near(fit.minX, 75.3), "Fit letterboxes at the guest's shape")
let fill = GameSurfaceLayout.rect(guest: guest, bounds: view, mode: .fill)
expect(near(fill.width, 844) && near(fill.height, 474.75) && fill.minY < 0, "Fill covers the view and crops")
expect(GameSurfaceLayout.rect(guest: guest, bounds: view, mode: .stretch) == view, "Stretch is the view")
let drawn = CGSize(width: 1024, height: 768)
let aspect = GameSurfaceLayout.rect(guest: guest, aspect: drawn, bounds: view, mode: .aspect)
expect(near(aspect.width / aspect.height * 3, 4) && near(aspect.height, 390), "Aspect follows the drawn shape")
expect(GameSurfaceLayout.rect(guest: guest, bounds: view, mode: .aspect) == fit, "Aspect is Fit until a frame is drawn")
let centre = GameSurfaceLayout.map(point: CGPoint(x: 422, y: 195), guest: guest, bounds: view, mode: .fit)
expect(near(centre.x, 640) && near(centre.y, 360), "the centre maps to the guest's centre")
let bar = GameSurfaceLayout.map(point: CGPoint(x: 10, y: 10), guest: guest, bounds: view, mode: .fit)
expect(bar.x == 0 && near(bar.y, 18.5), "a touch in the letterbox clamps to the edge")
let corner = GameSurfaceLayout.map(point: CGPoint(x: 844, y: 390), guest: guest, bounds: view, mode: .stretch)
expect(corner.x == 1279 && corner.y == 719, "mapping clamps to the last guest pixel")
let phone = GuestDisplay.defaultMode(forLandscapeView: CGSize(width: 844, height: 390))
let tablet = GuestDisplay.defaultMode(forLandscapeView: CGSize(width: 1024, height: 768))
expect(phone.w == 1280 && phone.h == 720, "phone default mode is 1280x720")
expect(tablet.w == 1152 && tablet.h == 864, "4:3 default mode is 1152x864 (cheapest 4:3 of at least 0.9 MP)")
expect(DisplayMode.allCases.map { $0.label } == ["Fit", "Fill", "Stretch", "Aspect"], "the four Aspect & scaling choices")

// ml1172: Resolution choices from the device's screen (points: shape; pixels: native).
typealias RC = ResolutionChoices
func screenOf(_ pw: CGFloat, _ ph: CGFloat, _ nw: CGFloat, _ nh: CGFloat) -> RC.Screen {
    RC.Screen(points: CGSize(width: pw, height: ph), pixels: CGSize(width: nw, height: nh))
}
func sizes(_ g: RC.Group) -> [String] { g.choices.map(\.value) }
let ipad = screenOf(1180, 820, 2360, 1640)          // 11-inch iPad
let ipad13 = screenOf(1376, 1032, 2752, 2064)       // 13-inch iPad, 4:3
let phone16 = screenOf(956, 440, 2868, 1320)        // iPhone 16 Pro Max, 19.5:9
let ig = RC.groups(for: ipad)
expect(RC.defaultSize(for: ipad) == (1280, 720) && RC.defaultSize(for: ipad13) == (1280, 720), "iPads, taller than 16:9: default 1280x720")
expect(sizes(ig[0]) == ["944x656", "1152x800", "1728x1200", "2360x1640"], "iPad 11: screen-shaped choices, then native")
expect(ig[0].choices.map(\.label) == ["944×656 · light", "1152×800 · ≈720p", "1728×1200 · ≈1080p", "2360×1640 · native"],
       "iPad 11: labels name each level")
expect(ig.map(\.title) == ["This screen's shape", "16:9 widescreen · bars above and below", "4:3 classic · bars at the sides"],
       "iPad 11: group titles say how the PC shapes fit")
expect(sizes(ig[1]) == ["960x540", "1280x720", "1600x900", "1920x1080", "2560x1440"] && sizes(ig[2]) == ["640x480", "800x600", "1024x768", "1280x960"],
       "iPad 11: the 16:9 and 4:3 sizes")
expect(ig.flatMap(\.choices).filter { $0.label.hasSuffix("· default") }.map(\.value) == ["1280x720"]
       && RC.groups(for: phone16).flatMap(\.choices).filter { $0.label.hasSuffix("· default") }.map(\.value) == ["1408x648"],
       "the one choice labelled default is the default")
expect(RC.formerDefaults(for: ipad, foldable: false) == ["1152x800"] && RC.formerDefaults(for: phone16, foldable: false).isEmpty
       && RC.formerDefaults(for: screenOf(667, 375, 1334, 750), foldable: false).isEmpty
       && RC.formerDefaults(for: screenOf(678, 466, 2034, 1398), foldable: true) == ["1152x792", "1152x808"],
       "entries moved to 1280x720: a tall screen's former defaults, both screens' on the foldable, none on a wide screen")
expect(!RC.fills(1408, 648, screen: ipad) && RC.fills(1408, 648, screen: phone16), "1408x648 is a phone's shape, not an iPad's")
expect(RC.defaultSize(for: phone16) == (1408, 648) && sizes(RC.groups(for: phone16)[0]) == ["1168x536", "1408x648", "1568x720", "2120x976", "2868x1320"],
       "iPhone 16 Pro Max: its own shape; the default stays 1408x648, its ≈720p; 720 lines for games that need them")
expect(RC.groups(for: phone16)[0].choices[2].label == "1568×720 · 720 lines" && RC.screen720(for: phone16)! == (1568, 720)
       && RC.screen720(for: ipad) == nil && RC.screen720(for: screenOf(667, 375, 1334, 750)) == nil,
       "720 lines only where the default has fewer (a phone), in the screen's shape")
let g13 = RC.groups(for: ipad13)
expect(g13[2].title == "4:3 classic · fills this screen" && RC.defaultSize(for: ipad13).h > 0, "iPad 13: 4:3 fills the screen")
let seG = RC.groups(for: screenOf(667, 375, 1334, 750))
expect(sizes(seG[0]).contains("1280x720") && !sizes(seG[1]).contains("1280x720") && seG[1].title.hasSuffix("fills this screen"),
       "iPhone SE: 1280x720 listed once, in its own shape")
expect(sizes(seG[0]).last == "1334x750" && !sizes(seG[0]).contains("1920x1080"), "iPhone SE: nothing past native")
expect(RC.extra("1408x648", in: ig, note: "saved")?.label == "1408×648 · saved" && RC.extra("944x656", in: ig, note: "saved") == nil
       && RC.extra("junk", in: ig, note: "saved") == nil, "a saved size none of the choices has is listed once")
expect(RC.metalFX(for: ipad, in: ig)?.label == "688×480 · for MetalFX 1.5×" && RC.metalFX(for: ipad13, in: g13) == nil
       && RC.metalFX(for: phone16, in: RC.groups(for: phone16))?.value == "1040x480",
       "MetalFX 1.5×: the screen's shape at 480 lines, not repeated where 4:3 already has 640x480")

// Controller navigation.
let c = LibraryController.shared
var got: [String] = []
let sub = c.commands.sink { got.append($0) }
func pump() { RunLoop.main.run(until: Date().addingTimeInterval(0.05)) }
c.configure(enabled: true, ownsInput: true)
c.sample(buttons: 0x0001, lx: 0, ly: 0); c.sample(buttons: 0, lx: 0, ly: 0)
c.sample(buttons: 0, lx: 30000, ly: 0); c.sample(buttons: 0, lx: 0, ly: 0)
c.sample(buttons: 0x1000, lx: 0, ly: 0); c.sample(buttons: 0, lx: 0, ly: 0)
pump()
expect(got == ["up", "right", "accept"], "library owns input: d-pad, stick and A navigate (\(got))")
expect(c.ownsInput, "library owns input")
// The Arcade rail uses the same live sampler on either side, in both phone layouts.
// Exercise individual presses and releases so a held face button cannot fire twice.
for duo in [false, true] {
    LibraryController.duoNavigation = duo
    for owns in [true, false] {
        c.configure(enabled: true, ownsInput: owns)
        got = []
        for mask: UInt16 in [1, 2, 4, 8, 0x1000, 0x2000, 0x100, 0x200, 0x4000, 0x8000, 0x10] {
            c.sample(buttons: mask, lx: 0, ly: 0)
            c.sample(buttons: mask, lx: 0, ly: 0)
            c.sample(buttons: 0, lx: 0, ly: 0)
        }
        for (x, y): (Int16, Int16) in [(0, 28000), (0, -28000), (-28000, 0), (28000, 0)] {
            c.sample(buttons: 0, lx: x, ly: y)
            c.sample(buttons: 0, lx: 0, ly: 0)
        }
        pump()
        let expected = ["up", "down", "left", "right", "accept", "back", "tab-previous", "tab-next",
                        "x", "add", "menu", "up", "down", "left", "right"]
        expect(got == (owns ? expected : []), "pad routes in menus and gameplay, Duo=\(duo) owns=\(owns): \(got)")
    }
}
LibraryController.duoNavigation = false
got = []
c.configure(enabled: true, ownsInput: false)
c.sample(buttons: 0x0010, lx: 0, ly: 0); c.sample(buttons: 0, lx: 0, ly: 0)
c.sample(buttons: 0x0030, lx: 0, ly: 0); c.sample(buttons: 0, lx: 0, ly: 0)
pump()
expect(got == ["menu"], "in a session only Back+Start opens the menu (\(got))")
expect(!c.ownsInput, "the game owns input in a session")
got = []
c.configure(enabled: false, ownsInput: true)
c.sample(buttons: 0x1000, lx: 0, ly: 0); pump()
expect(got.isEmpty && !c.ownsInput, "developer interface: no navigation")
_ = sub
exit(failed == 0 ? 0 : 1)
'''

c_src = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
'''
start = bridge.index('static uint64_t g_launch_exit')
end = bridge.index('static char *g_prefix_path')
c_src += 'void wine_launched_process_did_exit(int status);\nvoid wine_exit_status_reset(void);\nint wine_crash_exit_status(uint32_t *status);\n'
# round 577: the hook also hands the end to wine_session_note_launch_exit (checked in check-session-end.py); a stub here
c_src += 'static int g_noted_status = -1;\nvoid wine_session_note_launch_exit(int status) { g_noted_status = status; }\n'
c_src += bridge[start:end]
c_src += r'''
static int failed;
static void expect(int cond, const char *what) { printf("%s: %s\n", cond ? "PASS" : "FAIL", what); if (!cond) failed++; }
int main(void) {
    uint32_t status = 0;
    wine_exit_status_reset();
    expect(!wine_crash_exit_status(&status), "nothing recorded at the start of a session");
    wine_launched_process_did_exit(0);
    expect(g_noted_status == 0, "round 577: every end, error or not, is also handed to the session-end bookkeeping");
    expect(!wine_crash_exit_status(&status), "clean exit: no report");
    wine_launched_process_did_exit(0x40010004);
    expect(!wine_crash_exit_status(&status), "an informational status is not an error");
    wine_launched_process_did_exit((int)0xC0000005);
    expect(wine_crash_exit_status(&status) && status == 0xC0000005u, "the launched program's error status is recorded");
    expect(wine_crash_exit_status(NULL), "a NULL status pointer is allowed");
    wine_exit_status_reset();
    expect(!wine_crash_exit_status(&status), "reset clears the status");
    return failed ? 1 : 0;
}
'''

with tempfile.TemporaryDirectory() as tmp:
    sp = Path(tmp) / 'frontend.swift'
    sp.write_text(swift)
    r = subprocess.run(['swift', str(sp), str(Path(tmp) / 'drive_c')], capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    if r.returncode:
        sys.stdout.write(r.stderr[-4000:])
        failures.append('swift harness')
    cp = Path(tmp) / 'exit.c'
    cp.write_text(c_src)
    exe = Path(tmp) / 'exit'
    r = subprocess.run(['cc', '-std=c11', '-Wall', '-Werror', '-D_DEFAULT_SOURCE', '-o', str(exe), str(cp)],
                       capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stderr[-4000:])
        failures.append('C harness build')
    else:
        r = subprocess.run([str(exe)], capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode:
            failures.append('C harness')


print('check-frontend:', 'FAIL' if failures else 'PASS')
sys.exit(1 if failures else 0)
