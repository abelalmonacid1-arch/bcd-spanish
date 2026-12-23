#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The check a Steam game passes before Play, and the ids of BCD's games, compiled with swiftc on the
host and run (--require-swift makes swiftc's absence a failure):
  - SteamPlayCheck.blocker from app/Madeira/SteamGames.swift, with the production SteamGamesRules and
    SteamDirectStart blockers: the states of a Steam game, through BCD Dock and "The game";
  - BCDLiveID from app/Madeira/BCDLiveStore.swift: Steam and library ids round-trip; Epic, GOG and
    malformed ids are none of them.

  check-bcd-launch.py [--require-swift]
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
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + detail) if detail and not cond else ""))
    if not cond:
        failures += 1


def block(text, header):
    """The declaration starting at `header`, through its closing brace ("" when it is gone, so the
    checks that need it fail instead of the script stopping)."""
    p = text.find(header)
    if p < 0:
        print(f"MISSING: {header}")
        return ""
    a = text.index("{", p)
    n, b = 1, a + 1
    while n:
        n += (text[b] == "{") - (text[b] == "}")
        b += 1
    return text[p:b]


store = (APP / "BCDLiveStore.swift").read_text()
games = (APP / "SteamGames.swift").read_text()

# ---- behaviour: Game details' check, compiled ----------------------------------------------------
blocker_fn = block(games, "@MainActor static func blocker(_ entry: LibraryEntry) -> String? {")
SWIFTC = os.environ.get("SWIFTC") or shutil.which("swiftc")
rules_fn = block(games[games.index("enum SteamGamesRules {"):], "static func blocker(installed: Bool, client: Bool, signedIn: Bool, updating: Bool = false) -> String?")
direct_fn = block(games[games.index("enum SteamDirectStart {"):], "static func blocker(installed: Bool, program: String?, updating: Bool = false) -> String?")
steam_blocker = blocker_fn.replace("@MainActor ", "")
live_id = block(store, "enum BCDLiveID {")
PROGRAM = r'''
import Foundation
struct LibraryEntry {
    var steamAppID: Int?
    var steamStart: String?
    var steamProgram: String?
    var startsSteamGameDirectly: Bool { steamAppID != nil && steamStart == "game" }
}
struct DockGame { var id: Int; var installed: Bool }
final class SteamOwnedLibrary { static let shared = SteamOwnedLibrary(); var downloads: [Int: Int] = [:] }
final class SteamGamesModel { static let shared = SteamGamesModel(); var games: [DockGame] = [] }
enum MadeiraDock { static var clientInstalled = true }
enum SteamSignIn { static var isSignedIn = true }
enum SteamGamesRules {
RULES
}
enum SteamDirectStart {
DIRECT
}
enum SteamPlayCheck {
BLOCKER
}
LIVEID
var failed = 0
func expect(_ cond: Bool, _ what: String) { print((cond ? "PASS: " : "FAIL: ") + what); if !cond { failed += 1 } }
func reset() {
    SteamOwnedLibrary.shared.downloads = [:]
    SteamGamesModel.shared.games = [DockGame(id: 620, installed: true)]
    MadeiraDock.clientInstalled = true
    SteamSignIn.isSignedIn = true
}
let dock = LibraryEntry(steamAppID: 620, steamStart: nil, steamProgram: nil)
let direct = LibraryEntry(steamAppID: 620, steamStart: "game", steamProgram: "bin/game.exe")
let updating = "This game is still updating. Resume the update and let it finish, then play."
let partly = "Steam still lists this game as partly installed."
reset()
expect(SteamPlayCheck.blocker(LibraryEntry(steamAppID: nil)) == nil, "a game added from Files (or the desktop): no Steam check")
expect(SteamPlayCheck.blocker(dock) == nil && SteamPlayCheck.blocker(direct) == nil, "installed, client, signed in: Play")
SteamOwnedLibrary.shared.downloads = [620: 1]
expect(SteamPlayCheck.blocker(dock) == updating && SteamPlayCheck.blocker(direct) == updating, "an update downloading: wait for it")
SteamGamesModel.shared.games = [DockGame(id: 620, installed: false)]
expect(SteamPlayCheck.blocker(dock) == updating, "an update downloading is named before a partly installed record")
reset(); SteamGamesModel.shared.games = [DockGame(id: 620, installed: false)]
expect(SteamPlayCheck.blocker(dock) == partly && SteamPlayCheck.blocker(direct) == partly, "partly installed: no Play")
reset(); SteamGamesModel.shared.games = []
expect(SteamPlayCheck.blocker(dock) == partly, "a game Steam no longer lists counts as not installed")
reset(); MadeiraDock.clientInstalled = false
expect(SteamPlayCheck.blocker(dock)?.contains("Valve's client") == true && SteamPlayCheck.blocker(direct) == nil,
       "no client: BCD Dock waits, \"The game\" does not need it")
reset(); SteamSignIn.isSignedIn = false
expect(SteamPlayCheck.blocker(dock)?.contains("signed in") == true && SteamPlayCheck.blocker(direct) == nil,
       "signed out: BCD Dock waits, \"The game\" does not need a sign-in")
reset()
expect(SteamPlayCheck.blocker(LibraryEntry(steamAppID: 620, steamStart: "game", steamProgram: ""))?.contains("No program") == true,
       "\"The game\" without a program: pick one first")
let uuid = UUID()
expect(BCDLiveID.parse(BCDLiveID.steam(620)) == .steam(620) && BCDLiveID.parse(BCDLiveID.local(uuid)) == .local(uuid),
       "Steam and library ids round-trip")
expect(BCDLiveID.parse("epic.deathsdoor") == nil && BCDLiveID.parse("gog.moonscars") == nil && BCDLiveID.parse("steam.x") == nil,
       "BCDLiveID: Epic, GOG (its hook's) and malformed ids are none of Steam's or the library's")
exit(failed == 0 ? 0 : 1)
'''
if not SWIFTC:
    print("SKIP: no swiftc for the compiled checks")
    if args.require_swift:
        check(False, "swiftc is required (--require-swift)")
else:
    source = (PROGRAM.replace("RULES", rules_fn).replace("DIRECT", direct_fn)
              .replace("BLOCKER", steam_blocker).replace("LIVEID", live_id))
    with tempfile.TemporaryDirectory(prefix="bcd-launch-") as tmp:
        folder = Path(tmp)
        (folder / "main.swift").write_text(source)
        exe = folder / "check"
        build = subprocess.run([SWIFTC, "-swift-version", "5", "-o", str(exe), str(folder / "main.swift")],
                               capture_output=True, text=True)
        check(build.returncode == 0, "SteamPlayCheck.blocker and BCDLiveID compile on the host with stubs", build.stderr[-3000:])
        if build.returncode == 0:
            result = subprocess.run([str(exe)], capture_output=True, text=True)
            sys.stdout.write(result.stdout)
            check(result.returncode == 0, "the Steam check Game details asked and BCD's ids behave as the classic library did", result.stderr[-2000:])

print("check-bcd-launch:", "FAIL" if failures else "PASS")
sys.exit(1 if failures else 0)
