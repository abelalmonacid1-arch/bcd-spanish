#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Russell Barton: code taken from https://github.com/thebcd69/bcd-games (pull request #46 by rbarton124)
# under GPL-3.0-or-later with the Madeira Converter Exception and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""A BCD Dock session whose game died ends (round 579).

Dying Light 32FEAT (Dock, build 578, c0000005) and The Binding of Isaac VV5NHZ (Dock, build 576, c0000005): the game's
process ended, Valve's client counted the game over and the Dock host finished, but the session's own program is Wine's
desktop (explorer), which never closes by itself on iOS, so the session stayed on the dead desktop for good.
"""
from pathlib import Path
import json, os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
app = root / 'app/Madeira'
SWIFTC = os.environ.get('SWIFTC') or shutil.which('swiftc') or str(Path.home() / '.local/share/swiftly/bin/swiftc')
CC = os.environ.get('CC') or shutil.which('cc') or shutil.which('clang')
failures = 0


def require(condition, label):
    global failures
    print(('PASS: ' if condition else 'FAIL: ') + label)
    if not condition:
        failures += 1


rules_src = (app / 'DockGameEnd.swift').read_text(encoding='utf-8')
screen = (app / 'DockStartScreen.swift').read_text(encoding='utf-8')
bridge = (app / 'WineProcessBridge.m').read_text(encoding='utf-8')
process = (root / 'build/ntdll-unix/process_ios.c').read_text(encoding='utf-8')
screen_rules = screen[screen.index('// MARK: - Rules'):screen.index('// MARK: - Model')]
table = process[process.index('#define IOS_CHILD_SLOTS 32'):process.index("/* the machine of the child's main image, published to")]

# ------------------------------------------------------------------ 1. Swift: the rules
swift = r'''
import Foundation
var failures = 0
func require(_ condition: @autoclosure () -> Bool, _ label: String) {
    if condition() { print("PASS: " + label) } else { print("FAIL: " + label); failures += 1 }
}
typealias R = DockGameEndRules
let places = SteamLaunchScene.Places(clientRoot: "C:\\Program Files (x86)\\Steam")
let game = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Some Game\\Game.exe"
func ended(_ path: String, _ status: UInt32, ago: Double, lived: Double = 30, helper: Bool = false) -> DockProcess {
    DockProcess(path: path, helper: helper, running: false, status: status, endedAgo: ago, lived: lived)
}
func runs(_ path: String, helper: Bool = false) -> DockProcess { DockProcess(path: path, helper: helper, running: true) }
let hostDone = DockHostState(gameRan: true, gameOver: true, finished: true)
var hostAsked = 0
func verdict(_ processes: [DockProcess], untracked: Int = 0, complete: Bool = true, grace: Double = 10,
             closeRenderedCleanExit: Bool = false, host: DockHostState = hostDone) -> R.Verdict {
    hostAsked = 0
    return R.verdict(DockProcessTable(processes: processes, untracked: untracked, complete: complete), places: places, grace: grace,
                     closeRenderedCleanExit: closeRenderedCleanExit) {
        hostAsked += 1; return host
    }
}
// round 624: the same with the player's Close (anyStatus: a game that ended with any status is over)
func verdictAsked(_ processes: [DockProcess], untracked: Int = 0, complete: Bool = true, grace: Double = R.graceRange.lowerBound,
                  host: DockHostState = hostDone) -> R.Verdict {
    hostAsked = 0
    return R.verdict(DockProcessTable(processes: processes, untracked: untracked, complete: complete), places: places, grace: grace,
                     anyStatus: true) { hostAsked += 1; return host }
}
// round 625 (N-S18): the same before any frame reached the screen (rendered: false)
func verdictNoPicture(_ processes: [DockProcess], untracked: Int = 0, complete: Bool = true, grace: Double = 10,
                      host: DockHostState = hostDone) -> R.Verdict {
    hostAsked = 0
    return R.verdict(DockProcessTable(processes: processes, untracked: untracked, complete: complete), places: places, grace: grace,
                     rendered: false) { hostAsked += 1; return host }
}
// Wine's own programs and the Dock host, as the table lists them in a Dock session.
let dockhost = ended("C:\\windows\\system32\\dockhost.exe", 0, ago: 7)
let conhost = ended("C:\\windows\\system32\\conhost.exe", 0, ago: 7)

@main struct Checks {
    static func main() {
        // ---- the statuses
        require(R.isCrash(0xC0000005) && R.isCrash(0xC0000409) && R.isCrash(0xC000001D) && R.isCrash(0xC0000374),
                "access violation, stack overrun, illegal instruction, heap corruption are crashes")
        require(R.isCrash(0xC0000135) && R.isCrash(0xC0000018) && R.isCrash(0xC0000017), "a missing DLL, conflicting addresses, no memory are failures")
        require(R.isCrash(0xE06D7363) && R.isCrash(0xE000BEEF), "a C++ exception code and a game's own 0xE... exit are failures")
        require(R.isCrash(0x80000003) && R.isCrash(0xFFFFFFFF) && R.isCrash(0xFFFFFC8F), "the breakpoint exit and negative exit codes are failures")
        require(!R.isCrash(0) && !R.isCrash(1) && !R.isCrash(0xFF) && !R.isCrash(0x2329) && !R.isCrash(0xEAC9),
                "exit code 0 and small plain codes are not crashes (a game may end with 1 after a quit)")
        // Night round 2026-11-11 (G7 S2; Meccha Chameleon F4WD9B): 3 is abort()'s and Unreal's crash handler's exit code.
        require(R.isCrash(3) && R.abortStatus == 3 && !R.isCrash(2) && !R.isCrash(4), "exit code 3 (abort, Unreal's crash handler) is a failure; its neighbours are not")
        require(!R.isCrash(0x8007054F), "an installer's HRESULT-like exit code is not a crash")
        // Round 630 (agent G3 S19; RVW5FD): Wine's stub end ("unimplemented function ... aborting") is a crash; its neighbours are not.
        require(R.isCrash(0x80000100) && !R.isCrash(0x80000101) && !R.isCrash(0x100), "Wine's stub status 0x80000100 is a crash")

        // ---- the grace key
        require(R.grace(nil) == 10 && R.defaultGrace == 10, "no key: 10 s")
        require(R.grace("20") == 20 && R.grace(" 5 ") == 5 && R.grace("3") == 3, "a number of seconds")
        require(R.grace("0") == 3 && R.grace("1") == 3 && R.grace("100000") == 300, "clamped to 3...300")
        require(R.grace("abc") == 10 && R.grace("") == 10 && R.grace("nan") == 10 && R.grace("inf") == 10, "not a number: the default")

        // ---- the engine's text
        let text = "R\t0\t3.2\tC:\\Games\\X\\Game.exe\nE\t1\tc0000005\t12.5\t3.0\tC:\\Games\\X\\crashpad_handler.exe\nU\t2\n"
        let parsed = R.parse(text)
        require(parsed.complete && parsed.untracked == 2 && parsed.processes.count == 2, "R, E and U lines are read")
        require(parsed.processes[0].running && !parsed.processes[0].helper && parsed.processes[0].path == "C:\\Games\\X\\Game.exe", "a running process")
        require(!parsed.processes[1].running && parsed.processes[1].helper && parsed.processes[1].status == 0xC0000005
                && parsed.processes[1].endedAgo == 12.5 && parsed.processes[1].lived == 3.0, "an ended one: status in hex, helper flag, times")
        require(parsed.processes[1].fileName == "crashpad_handler.exe" && DockProcess(path: "", helper: false, running: true).fileName == "?",
                "the file name only, lower case")
        require(!R.parse("R\t0\t3.2\tC:\\a.exe\nT\n").complete, "a cut text (T) is incomplete")
        require(!R.parse("R\t0\tx\tC:\\a.exe\n").complete && !R.parse("E\t0\tzz\t1\t1\tC:\\a.exe\n").complete && !R.parse("X\t1\n").complete,
                "a malformed or unknown line is incomplete")
        require(R.parse("").processes.isEmpty && R.parse("").complete, "an empty snapshot is empty and complete")

        // ---- the verdict: Dying Light 32FEAT (facts from the log)
        // game 6.4 s before the host's "game ended", host and its conhost gone: the game ended 12 s ago, 3 s lived
        let dying = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Dying Light\\DyingLightGame.exe"
        let finished = verdict([dockhost, conhost, ended(dying, 0xC0000005, ago: 12.0, lived: 3.1)])
        require(finished == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 3.1), "32FEAT: game ended c0000005 12 s ago, host finished: the session ends")
        require(hostAsked == 1, "the host's report is read only once everything else favours the end")
        require(verdict([dockhost, conhost, ended(dying, 0xC0000005, ago: 4)]) == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "grace"),
                "4 s after the crash: inside the grace time, wait")
        require(hostAsked == 0, "inside the grace time the report is not read")
        require(verdict([dockhost, conhost, ended(dying, 0xC0000005, ago: 10)]) == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 30),
                "exactly the grace time: end")
        require(verdict([dockhost, ended(dying, 0xC0000005, ago: 5)], grace: 3) == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 30),
                "the key's grace is used")

        // ---- the host must agree (Valve's client counted the game over, the host finished)
        let gone = [dockhost, ended(dying, 0xC0000005, ago: 20)]
        require(verdict(gone, host: DockHostState(gameRan: false, gameOver: false, finished: false))
                == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "host-never-saw-the-game-run"), "the host never saw the game run: wait")
        require(verdict(gone, host: DockHostState(gameRan: true, gameOver: false, finished: false))
                == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "host-still-counts-the-game"), "Valve's client still counts the game: wait")
        require(verdict(gone, host: DockHostState(gameRan: true, gameOver: true, finished: false))
                == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "host-not-finished"), "the host has not finished: wait")
        // Round 668 (G2 S3; Enshrouded 9DE6YV): helper field 4 = the process started a crash uploader before it ended
        let ens = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Enshrouded\\enshrouded.exe"
        let rep = R.parse("E\t4\t2a\t20.0\t200.0\t\(ens)\nE\t1\t0\t15.0\t5.0\t\(ens)\nE\t0\t0\t7.0\t300.0\tC:\\windows\\system32\\dockhost.exe\n")
        require(rep.complete && rep.processes[0].crashReported && !rep.processes[0].helper && rep.processes[1].helper && !rep.processes[1].crashReported,
                "helper field 4: started a crash reporter (not a helper); 1: a helper")
        require(verdict(rep.processes) == .end(status: 0x2a, file: "enshrouded.exe", lived: 200),
                "the game that started a crash uploader and ended with 42 is a crash: the session ends")
        require(verdict(R.parse("E\t0\t2a\t20.0\t200.0\t\(ens)\n").processes) == .none,
                "exit code 42 without a crash uploader stays as before (nothing to say)")
        // Round 668 (G2 S2; Enshrouded 0GS36Y and 15 more build-665 logs): the host crashed at its shutdown before writing probe-result
        let hostCrash = ended("C:\\windows\\system32\\dockhost.exe", 0xC0000005, ago: 7)
        require(verdict([hostCrash, ended(dying, 0xC0000005, ago: 20)], host: DockHostState(gameRan: true, gameOver: true, finished: false))
                == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 30), "the host crashed after the game ended: the session ends")
        require(verdict([hostCrash, runs("C:\\windows\\system32\\dockhost.exe"), ended(dying, 0xC0000005, ago: 20)],
                        host: DockHostState(gameRan: true, gameOver: true, finished: false))
                == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "host-not-finished"), "a host that runs again keeps the wait")
        require(verdict([hostCrash, ended(dying, 0xC0000005, ago: 20)], host: DockHostState(gameRan: true, gameOver: false, finished: false))
                == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "host-still-counts-the-game"),
                "a crashed host that never counted the game over keeps the wait")
        require(R.hostCrashed(DockProcessTable(processes: [dockhost])) == false && R.hostCrashed(DockProcessTable(processes: [hostCrash])),
                "only a host gone with an error status counts as crashed")

        // Reignbreaker 43K3DK. The game played and quit with zero, then the Dock host crashed after recording game-over.
        let re = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Reignbreaker\\Reignbreaker.exe"
        let cleanGame = ended(re, 0, ago: 28, lived: 295)
        let crashedDock = ended("C:\\windows\\system32\\dockhost.exe", 0xC0000005, ago: 16)
        let crashedState = DockHostState(gameRan: true, gameOver: true, finished: false)
        require(verdict([cleanGame, crashedDock], host: crashedState) == .cleanExitAfterHostCrash(file: "reignbreaker.exe", lived: 295),
                "43K3DK: a clean exit followed by the Dock host crashing still closes the finished session")
        require(verdict([cleanGame, crashedDock], host: hostDone) == .none,
                "a normal host report leaves the existing clean-exit path alone")
        require(verdict([cleanGame, crashedDock, runs("C:\\windows\\system32\\dockhost.exe")], host: crashedState) == .none,
                "a restarted system Dock host keeps the existing path")
        let cleanDockLater = ended("C:\\windows\\system32\\dockhost.exe", 0, ago: 8)
        require(verdict([cleanGame, crashedDock, cleanDockLater], host: crashedState) == .none,
                "an older crash followed by a clean host exit is not a shutdown crash")
        let olderCrash = ended("C:\\windows\\system32\\dockhost.exe", 0xC0000005, ago: 29)
        require(verdict([cleanGame, olderCrash], host: crashedState) == .none,
                "a host crash before the game left does not end a clean game")
        require(verdict([cleanGame, hostCrash], host: crashedState) == .none,
                "a recent host crash has its own grace period")
        require(verdict([cleanGame, crashedDock, runs(game)], host: crashedState) == .none
                && verdict([cleanGame, crashedDock, runs("")], host: crashedState) == .none,
                "a live game or a live unknown process blocks the new clean-exit path")
        require(verdict([cleanGame, crashedDock], untracked: 1, host: crashedState) == .wait(status: 0, file: "reignbreaker.exe", why: "untracked-process")
                && verdict([cleanGame, crashedDock], complete: false, host: crashedState) == .wait(status: 0, file: "reignbreaker.exe", why: "table-incomplete"),
                "the new path requires a complete process table with no untracked spawns")
        let noGameOver = DockHostState(gameRan: true, gameOver: false, finished: false)
        require(verdict([cleanGame, crashedDock], host: noGameOver) == .wait(status: 0, file: "reignbreaker.exe", why: "host-still-counts-the-game"),
                "the host must have counted the game over")

        // Wandering Sword H9Z9PX. The game and its wrapper exited with zero after rendering.
        let swords = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Wandering Sword\\Wandering_Sword\\Binaries\\Win64\\JH-Win64-Shipping.exe"
        let swordWrapper = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Wandering Sword\\JH.exe"
        let cleanHost = DockHostState(gameRan: true, gameOver: true, finished: true, finishedCleanly: true)
        let finishedSword = [ended(swords, 0, ago: 183, lived: 20), ended(swordWrapper, 0, ago: 182, lived: 21), dockhost]
        require(verdict(finishedSword, host: cleanHost) == .none && hostAsked == 0,
                "the trial off keeps the current clean-exit policy")
        require(verdict(finishedSword, closeRenderedCleanExit: true, host: cleanHost) == .renderedCleanExit(file: "jh.exe", lived: 21),
                "H9Z9PX: a clean game and a completed host end the session with the trial on")
        require(verdict(finishedSword, closeRenderedCleanExit: true, host: hostDone) == .none,
                "a nonzero host result does not prove a clean exit")
        require(verdict(finishedSword, closeRenderedCleanExit: true, host: crashedState) == .wait(status: 0, file: "jh.exe", why: "host-not-finished"),
                "a host that still has no result is given time to finish")
        require(verdict(finishedSword, untracked: 1, closeRenderedCleanExit: true, host: cleanHost) == .wait(status: 0, file: "jh.exe", why: "untracked-process")
                && verdict(finishedSword, complete: false, closeRenderedCleanExit: true, host: cleanHost) == .wait(status: 0, file: "jh.exe", why: "table-incomplete")
                && verdict(finishedSword + [runs("")], closeRenderedCleanExit: true, host: cleanHost) == .wait(status: 0, file: "jh.exe", why: "game-still-runs")
                && verdict(finishedSword + [runs(swords)], closeRenderedCleanExit: true, host: cleanHost) == .wait(status: 0, file: "jh.exe", why: "game-still-runs"),
                "the clean-exit trial never ends a session with incomplete process state or a live game")
        require(verdict([ended(swordWrapper, 0, ago: 8, lived: 21)], closeRenderedCleanExit: true, host: cleanHost) == .wait(status: 0, file: "jh.exe", why: "grace"),
                "the grace period still gives the game time to restart")

        // ---- anything of the game still running keeps the session
        require(verdict([dockhost, ended(dying, 0xC0000005, ago: 60), runs(game)]) == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "game-still-runs"),
                "a launcher's relaunch (another program of the game runs): wait, however long ago the first ended")
        require(verdict([dockhost, runs(dying)]) == .none, "the game runs, nothing ended: nothing to say")
        require(verdict([ended(dying, 0xC0000005, ago: 60), runs("C:\\Program Files (x86)\\Steam\\steamapps\\common\\Some Game\\Launcher.exe")])
                == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "game-still-runs"), "a running launcher keeps the session")
        require(verdict([ended(dying, 0xC0000005, ago: 60), runs("")]) == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "game-still-runs"),
                "a running program whose folder is unknown may be the game: wait")
        require(verdict([ended(dying, 0xC0000005, ago: 60), ended("", 0xC0000005, ago: 1)]) == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 30),
                "an ended program with an unknown folder is never counted as the game")

        // ---- spawns the engine could not track, and a cut table: never end
        require(verdict([dockhost, ended(dying, 0xC0000005, ago: 60)], untracked: 1) == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "untracked-process"),
                "a spawn past the table: wait")
        require(verdict([dockhost, ended(dying, 0xC0000005, ago: 60)], complete: false) == .wait(status: 0xC0000005, file: "dyinglightgame.exe", why: "table-incomplete"),
                "a cut table: wait")

        // ---- exit code 0 and plain codes keep today's behaviour
        require(verdict([dockhost, ended(dying, 0, ago: 60)]) == .none, "the game ended with 0: nothing")
        require(verdict([dockhost, ended(dying, 1, ago: 60)]) == .none && verdict([dockhost, ended(dying, 2, ago: 60)]) == .none, "plain codes 1 and 2 after a long run: nothing")
        // Night round 2026-11-11 (G7 S2, F4WD9B): the game ended with 3 after playing: end, as an error status
        require(verdict([dockhost, ended(dying, 3, ago: 60, lived: 600)]) == .end(status: 3, file: "dyinglightgame.exe", lived: 600),
                "exit code 3 (Unreal's crash handler) after a long run: the session ends")
        require(verdict([dockhost, ended(dying, 3, ago: 60, lived: 600)], host: DockHostState(gameRan: true, gameOver: false, finished: false))
                == .wait(status: 3, file: "dyinglightgame.exe", why: "host-still-counts-the-game"), "with 3, the host's conditions still hold")
        require(verdict([dockhost, ended(dying, 3, ago: 60, lived: 600), runs(game)]) == .wait(status: 3, file: "dyinglightgame.exe", why: "game-still-runs"),
                "with 3, a program of the game that runs keeps the session")
        require(verdict([dockhost, ended(dying, 0xC0000005, ago: 300), ended(game, 0, ago: 50)]) == .none,
                "an early crash of one program, the game's own last end is 0: nothing (the LAST program decides)")
        // B0WPX1: a launcher/wrapper that started before the game's crash and exited 0 just after waiting on it
        let wrapper = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Some Game\\LauncherWrapper.exe"
        require(verdict([dockhost, ended(dying, 0xC0000005, ago: 50, lived: 99), ended(wrapper, 0, ago: 48, lived: 102)])
                == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 99),
                "wrapper started earlier and exited 0 after child crashed: surface child crash")
        require(verdictNoPicture([dockhost, ended(dying, 0xC0000005, ago: 50, lived: 99), ended(wrapper, 0, ago: 48, lived: 102)])
                == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 99),
                "wrapper lived >= 30s with no frame and exited 0 after child crashed: surface child crash")
        require(verdict([dockhost, ended(dying, 0xC0000005, ago: 200, lived: 30), ended(game, 0, ago: 100, lived: 40)]) == .none,
                "a separate program started after the earlier crash ended and exited 0: keep .none")

        // ---- round 625 (N-S18; QQ0BEX and about 40 Dock logs): it closed by itself with 0 within 30 s, before any frame
        let brotato = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Brotato\\Brotato.exe"
        require(verdictNoPicture([dockhost, ended(brotato, 0, ago: 60, lived: 5)]) == .end(status: 0, file: "brotato.exe", lived: 5),
                "0 after 5 s, no frame, the host finished, nothing runs: end")
        require(verdict([dockhost, ended(brotato, 0, ago: 60, lived: 5)]) == .none, "the same after frames were drawn: nothing (today's rule)")
        require(verdictNoPicture([dockhost, ended(brotato, 0, ago: 60, lived: 40)]) == .none
                && verdictNoPicture([dockhost, ended(brotato, 0, ago: 60, lived: 30)]) == .none, "it lived 30 s or more: nothing")
        // Night round 2026-11-11 (G2 S11, T2 S-IS1; Black Mesa 8V90T6: Valve's crash handler ends the game with exit code 1, 17 s, 2 frames; Isaac
        // CMXRG6: 0x58203a6e after 14 s with no frame): any status of a program that closed within 30 s without a picture ends the session.
        let blackMesa = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Black Mesa\\bms.exe"
        let isaac = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\The Binding of Isaac Rebirth\\isaac-ng.exe"
        require(verdictNoPicture([dockhost, ended(blackMesa, 1, ago: 60, lived: 17)]) == .end(status: 1, file: "bms.exe", lived: 17),
                "Black Mesa: exit code 1 after 17 s, no picture, the host finished, nothing runs: end")
        require(verdictNoPicture([dockhost, ended(isaac, 0x58203a6e, ago: 60, lived: 14)]) == .end(status: 0x58203a6e, file: "isaac-ng.exe", lived: 14),
                "Isaac: an odd status after 14 s, no picture: end")
        require(verdict([dockhost, ended(blackMesa, 1, ago: 60, lived: 17)]) == .none, "the same after frames were drawn: nothing (the game played)")
        require(verdictNoPicture([dockhost, ended(blackMesa, 2, ago: 60, lived: 40)]) == .none, "code 2 after 40 s: nothing")
        require(verdictNoPicture([dockhost, ended(blackMesa, 1, ago: 4, lived: 17)]) == .wait(status: 1, file: "bms.exe", why: "grace"), "code 1 within the grace: wait")
        require(verdictNoPicture([dockhost, ended(blackMesa, 1, ago: 60, lived: 17)], host: DockHostState(gameRan: true, gameOver: false, finished: false))
                == .wait(status: 1, file: "bms.exe", why: "host-still-counts-the-game"), "code 1 while Valve's client still counts the game: wait")
        require(verdictNoPicture([dockhost, ended(game, 1, ago: 60, lived: 5), runs(blackMesa)]) == .wait(status: 1, file: "game.exe", why: "game-still-runs"),
                "a launcher that left with 1 while the game runs: wait")
        require(R.shortExitWords(file: "brotato.exe", lived: 5, status: 0)
                == "brotato.exe closed by itself 5 seconds after it started, before it showed a picture. If it showed a message, that is the reason.",
                "exit code 0 keeps its round 625 words")
        require(R.shortExitWords(file: "bms.exe", lived: 17.6, status: 1).contains("exit code 0x1") && R.shortExitWords(file: "bms.exe", lived: 17.6, status: 1).contains("crash reporter"),
                "another code names itself and the crash reporter")
        require(verdictNoPicture([dockhost, ended(brotato, 0, ago: 4, lived: 5)]) == .wait(status: 0, file: "brotato.exe", why: "grace"),
                "within the grace: wait")
        require(verdictNoPicture([dockhost, ended(brotato, 0, ago: 60, lived: 5)], host: DockHostState(gameRan: true, gameOver: false, finished: false))
                == .wait(status: 0, file: "brotato.exe", why: "host-still-counts-the-game"), "Valve's client still counts the game (a relaunch): wait")
        require(verdictNoPicture([dockhost, ended(game, 0, ago: 60, lived: 5), runs(brotato)]) == .wait(status: 0, file: "game.exe", why: "game-still-runs"),
                "a launcher that started the game (a program of it runs): wait")
        require(verdictNoPicture([dockhost, ended(brotato, 0, ago: 60, lived: 5)], untracked: 1) == .wait(status: 0, file: "brotato.exe", why: "untracked-process"),
                "an untracked program: wait")
        require(verdictNoPicture([dockhost, ended(dying, 0xC0000005, ago: 60, lived: 5)]) == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 5),
                "a crash before any frame ends as before")
        require(verdictNoPicture([dockhost]) == .none, "no program of the game: nothing")

        // ---- round 624 (Cuphead PDKQP7 "Close game bug"): after the player's Close, a game that ended with any status is over
        let cuphead = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Cuphead\\Cuphead.exe"
        require(verdictAsked([dockhost, ended(cuphead, 0, ago: 4, lived: 330)]) == .end(status: 0, file: "cuphead.exe", lived: 330),
                "Close, the game quit with 0, the host finished, nothing runs: end")
        require(verdictAsked([dockhost, ended(cuphead, 1, ago: 4)]) == .end(status: 1, file: "cuphead.exe", lived: 30), "a plain code after Close: end")
        require(verdict([dockhost, ended(cuphead, 0, ago: 60)]) == .none, "without the Close the clean quit keeps today's behaviour")
        require(verdictAsked([dockhost, ended(cuphead, 0, ago: 1)]) == .wait(status: 0, file: "cuphead.exe", why: "grace"),
                "within the 3 s grace (a launcher that hands over to the game): wait")
        require(verdictAsked([dockhost, ended(game, 0, ago: 60), runs(cuphead)]) == .wait(status: 0, file: "game.exe", why: "game-still-runs"),
                "Close while a program of the game runs: wait (the Alt+F4 closes it as before)")
        // ---- round 626 (agent P S11; BV5WT9 and 13 archive sessions): after Close, Rockstar's resident launcher is not the game
        let rdr2 = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Red Dead Redemption 2\\RDR2.exe"
        let rLauncher = "C:\\Program Files\\Rockstar Games\\Launcher\\Launcher.exe"
        let rService = "C:\\Program Files\\Rockstar Games\\Launcher\\RockstarService.exe"
        require(verdictAsked([dockhost, ended(rdr2, 0, ago: 6, lived: 900), runs(rLauncher), runs(rService), runs(rService)])
                    == .end(status: 0, file: "rdr2.exe", lived: 900),
                "Close, RDR2 ended 0, the host finished, only Rockstar's launcher and service run: end with the game's status")
        require(verdictAsked([dockhost, ended(rService, 0xC0000135, ago: 300), ended(rdr2, 0, ago: 6, lived: 900), runs(rLauncher)])
                    == .end(status: 0, file: "rdr2.exe", lived: 900),
                "an earlier RockstarService.exe that ended with c0000135 is not shown as the game's crash")
        require(verdict([dockhost, ended(rdr2, 0, ago: 60), runs(rLauncher)]) == .none,
                "without the Close the launcher still counts (today's behaviour)")
        // ---- round 631 (round 630 agent R S2; GJDXG6): after Close, Rockstar's Steam entry program waiting on its box is not the game
        let playGTAV = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Grand Theft Auto V\\PlayGTAV.exe"
        let gta5 = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Grand Theft Auto V\\GTA5.exe"
        let scHelper = "C:\\Program Files\\Rockstar Games\\Social Club\\SocialClubHelper.exe"
        require(verdictAsked([dockhost, runs(playGTAV), ended(gta5, 0, ago: 44, lived: 900), ended(rLauncher, 0xFFFF7001, ago: 40),
                              ended(scHelper, 0xC0000005, ago: 40)]) == .end(status: 0, file: "gta5.exe", lived: 900),
                "Close, GTA V ended 0, the Launcher died, PlayGTAV.exe waits on its box: end with the game's status")
        require(verdict([dockhost, runs(playGTAV), ended(gta5, 0, ago: 44, lived: 900), ended(rLauncher, 0xFFFF7001, ago: 40)])
                    == .wait(status: 0xFFFF7001, file: "launcher.exe", why: "game-still-runs"),
                "without the Close the entry program still counts (today's behaviour: the Launcher's crash waits on it)")
        require(verdictAsked([dockhost, runs(playGTAV), runs(gta5), ended(rLauncher, 0xFFFF7001, ago: 40)]) == .none,
                "Close while GTA5.exe still runs: nothing ends")
        require(verdictAsked([dockhost, runs(playGTAV), runs(gta5), ended(gta5, 0, ago: 44, lived: 30)])
                    == .wait(status: 0, file: "gta5.exe", why: "game-still-runs"),
                "Close while a second GTA5.exe runs: the game keeps it waiting")
        require(R.isRockstarEntryStub(playGTAV) && R.isRockstarEntryStub("C:\\Program Files (x86)\\Steam\\steamapps\\common\\Grand Theft Auto IV\\GTAIV\\PlayGTAIV.exe")
                && !R.isRockstarEntryStub("C:\\Games\\Grand Theft Auto V\\PlayGTAV.exe") && !R.isRockstarEntryStub(gta5) && !R.isRockstarEntryStub(cuphead),
                "an entry program is one of Rockstar's names inside a Steam game folder")
        require(R.isResidentLauncher("C:\\Program Files (x86)\\Rockstar Games\\Social Club\\SocialClubHelper.exe")
                && !R.isResidentLauncher(rdr2) && !R.isResidentLauncher(cuphead),
                "the resident launcher is Rockstar's folder only")
        // ---- madeira-bcd: Ubisoft Connect's client is resident after Close too, but a game the client installed below it is a game
        let fc3 = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Far Cry 3\\bin\\farcry3_d3d11.exe"
        let uFolder = "C:\\Program Files (x86)\\Ubisoft\\Ubisoft Game Launcher\\"
        require(verdictAsked([dockhost, ended(fc3, 0, ago: 6, lived: 900), runs(uFolder + "upc.exe"), runs(uFolder + "UplayService.exe"),
                              runs(uFolder + "UplayWebCore.exe"), runs(uFolder + "UplayWebCore.exe"), runs(uFolder + "UbisoftGameLauncher.exe")])
                    == .end(status: 0, file: "farcry3_d3d11.exe", lived: 900),
                "Close, Far Cry 3 ended 0, the host finished, only Ubisoft Connect's client runs: end with the game's status")
        require(verdict([dockhost, ended(fc3, 0, ago: 60), runs(uFolder + "upc.exe")]) == .none,
                "without the Close the client still counts (today's behaviour)")
        require(verdictAsked([dockhost, ended(fc3, 0, ago: 6, lived: 900), runs(uFolder + "upc.exe"), runs(uFolder + "games\\Far Cry 3\\bin\\farcry3.exe")])
                    == .wait(status: 0, file: "farcry3_d3d11.exe", why: "game-still-runs"),
                "a game below the client's folder that still runs keeps the session open")
        require(verdictAsked([dockhost, ended(fc3, 0, ago: 6, lived: 900), runs(uFolder + "shareplay\\SharePlayClient.exe")])
                    == .wait(status: 0, file: "farcry3_d3d11.exe", why: "game-still-runs"),
                "a program in a folder below the client's own is not taken for the client")
        require(R.isResidentLauncher(uFolder + "upc.exe") && R.isResidentLauncher("C:\\Program Files\\Ubisoft\\Ubisoft Game Launcher\\UPLAYWEBCORE.EXE")
                && R.isResidentLauncher("c:/program files (x86)/ubisoft/ubisoft game launcher/UbisoftConnect.exe")
                && !R.isResidentLauncher(uFolder + "games\\Far Cry 3\\bin\\farcry3.exe") && !R.isResidentLauncher(uFolder + "shareplay\\SharePlayClient.exe")
                && !R.isResidentLauncher("C:\\Program Files (x86)\\Ubisoft\\Ubisoft Game Launcher2\\upc.exe") && !R.isResidentLauncher("C:\\Program Files (x86)\\Ubisoft\\upc.exe")
                && !R.isResidentLauncher(fc3),
                "the resident client is the programs directly in Ubisoft Game Launcher's folder, any case, either slash; nothing below it, no look-alike folder, no game")
        require(verdictAsked([dockhost, ended(cuphead, 0, ago: 60)], host: DockHostState(gameRan: true, gameOver: true, finished: false))
                == .wait(status: 0, file: "cuphead.exe", why: "host-not-finished"), "the host has not finished: wait")
        require(verdictAsked([dockhost, ended(cuphead, 0, ago: 60)], host: DockHostState(gameRan: false, gameOver: false, finished: false))
                == .wait(status: 0, file: "cuphead.exe", why: "host-never-saw-the-game-run"), "Close before the game ever ran: wait")
        require(verdictAsked([dockhost, ended(cuphead, 0, ago: 60)], untracked: 1) == .wait(status: 0, file: "cuphead.exe", why: "untracked-process"),
                "an untracked program: wait")
        require(verdictAsked([dockhost, ended(cuphead, 0, ago: 60)], complete: false) == .wait(status: 0, file: "cuphead.exe", why: "table-incomplete"),
                "a cut table: wait")
        require(verdictAsked([dockhost]) == .none && verdictAsked([]) == .none, "Close with no program of the game: nothing")
        require(verdictAsked([dockhost, ended(dying, 0xC0000005, ago: 10)]) == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 30),
                "a crash after Close still ends the session")
        require(verdict([dockhost, ended(game, 0, ago: 300), ended(dying, 0xC0000005, ago: 50)])
                == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 30), "the last program crashed: end")

        // ---- who is not the game
        require(verdict([dockhost, ended("C:\\windows\\system32\\dockhost.exe", 0xC0000005, ago: 60)]) == .none, "the Dock host and Wine's own programs (under C:\\windows) are never the game")
        require(verdict([ended("C:\\windows\\system32\\conhost.exe", 0xC0000005, ago: 60), ended(game, 0, ago: 70)]) == .none, "a crashed console host does not decide")
        let client = "C:\\Program Files (x86)\\Steam\\bin\\steamservice.exe"
        require(verdict([ended(client, 0xC0000005, ago: 60)]) == .none, "a program of Valve's client folder is not the game")
        require(verdict([ended(dying, 0xC0000005, ago: 60), runs(client)]) == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 30),
                "a running program of Valve's client does not keep the session")
        // Valve's service program lives beside the client's folder (Common Files\Steam), from the CEG preparation
        let service = "C:\\Program Files (x86)\\Common Files\\Steam\\SteamService.exe"
        require(R.valveShared(places) == "c:\\program files (x86)\\common files\\steam\\", "Valve's shared folder is derived from the client folder")
        require(R.valveShared(SteamLaunchScene.Places(clientRoot: "D:\\Valve")) == "d:\\common files\\valve\\" && R.valveShared(SteamLaunchScene.Places(clientRoot: "C:")) == nil,
                "and follows another root; a root without a parent gives none")
        require(verdict([ended(dying, 0xC0000005, ago: 60), runs(service)]) == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 30),
                "Valve's service program running does not keep the session")
        require(verdict([ended(service, 0xC0000005, ago: 60), ended(game, 0, ago: 80)]) == .none && verdict([ended(service, 0xC0000005, ago: 60)]) == .none,
                "and one that crashed is not the game")
        require(verdict([ended("C:\\Program Files (x86)\\Steam\\steamapps\\common\\G\\Game.exe", 0xC0000005, ago: 60)]) == .end(status: 0xC0000005, file: "game.exe", lived: 30),
                "a game inside the client's steamapps library IS the game")
        require(verdict([ended("C:\\SteamLibrary\\steamapps\\common\\G\\Game.exe", 0xC0000005, ago: 60)]) == .end(status: 0xC0000005, file: "game.exe", lived: 30),
                "a game in another library folder is the game")
        require(verdict([ended("\\??\\C:\\Games\\G\\Game.exe", 0xC0000005, ago: 60)]) == .end(status: 0xC0000005, file: "game.exe", lived: 30), "an NT-form path is read the same way")
        require(verdict([ended("C:\\Games\\G\\CrashReportClient.exe", 0xC0000005, ago: 60, helper: true), ended(game, 0, ago: 80)]) == .none,
                "a crash reporter (the engine's helper flag) that crashed does not decide")
        require(verdict([ended(dying, 0xC0000005, ago: 60), runs("C:\\Games\\G\\UnityCrashHandler64.exe", helper: true)])
                == .end(status: 0xC0000005, file: "dyinglightgame.exe", lived: 30), "a running crash handler does not keep the session")
        require(verdict([]) == .none && verdict([dockhost]) == .none, "no program of the game: nothing")
        // one-time installers ran before the host: their (non-zero) ends come before the game's, which then decides
        let installer = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Steamworks Shared\\_CommonRedist\\vcredist\\vc_redist.x86.exe"
        require(verdict([ended(installer, 0x8007054F, ago: 400), ended(installer, 0xC000001D, ago: 395), runs(dying)]) == .wait(status: 0xC000001D, file: "vc_redist.x86.exe", why: "game-still-runs"),
                "an installer's crash while the game runs: wait (never an end)")
        require(verdict([ended(installer, 0xC000001D, ago: 395), ended(dying, 0, ago: 20)]) == .none,
                "an installer's crash earlier and the game's normal end later: nothing")

        // ---- a launch that failed and no game ran (round 580): Spec Ops 2FRXXM / NEXHHM and Risen 2 9DBDZ6, probe-result 49
        func failed(_ processes: [DockProcess], untracked: Int = 0, complete: Bool = true,
                    host: R.DockHostResult = R.DockHostResult(result: 49, gameRan: false)) -> R.FailedLaunch? {
            hostAsked = 0
            return R.failedLaunch(DockProcessTable(processes: processes, untracked: untracked, complete: complete), places: places) {
                hostAsked += 1; return host
            }
        }
        let cegService = "C:\\Program Files (x86)\\Common Files\\Steam\\SteamService.exe"
        let steamClient = "C:\\Program Files (x86)\\Steam\\steam.exe"
        // the processes of 2FRXXM after the host finished: Wine's own programs, Valve's client and its service, nothing of the game
        let ceg = [conhost, ended("C:\\windows\\system32\\dockhost.exe", 49, ago: 20), runs(client), runs(service), runs(steamClient)]
        require(failed(ceg) == R.FailedLaunch(result: 49, blocked: nil), "CEG error 49, no game process: a failed launch")
        require(hostAsked == 1, "the report is read once, when nothing of the game runs")
        require(failed(ceg, host: R.DockHostResult(result: 34, gameRan: false)) == R.FailedLaunch(result: 34, blocked: nil)
                && failed(ceg, host: R.DockHostResult(result: 42, gameRan: false)) == R.FailedLaunch(result: 42, blocked: nil),
                "any non-zero result of a host that finished and never saw the game run (a sign-in, a registry step)")
        require(failed(ceg, host: R.DockHostResult(result: nil, gameRan: false)) == nil, "the host has not finished: nothing")
        require(failed(ceg, host: R.DockHostResult(result: 0, gameRan: false)) == nil, "the host finished well: nothing")
        require(failed(ceg, host: R.DockHostResult(result: 46, gameRan: true)) == nil && failed(ceg, host: R.DockHostResult(result: 0, gameRan: true)) == nil,
                "the game ran: that is the crash rule's, never this one")
        require(failed([runs(game)] + ceg) == nil && hostAsked == 0, "a program of the game runs: nothing, and the report is not read")
        require(failed([runs(game, helper: true)] + ceg) == R.FailedLaunch(result: 49, blocked: nil), "a running crash handler is not the game")
        require(failed([runs("")] + ceg) == nil, "a running program whose folder is unknown may be the game: nothing")
        require(failed([ended(dying, 0xC0000005, ago: 1)] + ceg, host: R.DockHostResult(result: 49, gameRan: false)) == R.FailedLaunch(result: 49, blocked: nil),
                "a program of the game that ended does not stop the rule (it is the host's report that decides)")
        require(failed(ceg, untracked: 1) == R.FailedLaunch(result: 49, blocked: "untracked-process"), "a spawn past the table: blocked")
        require(failed(ceg, complete: false) == R.FailedLaunch(result: 49, blocked: "table-incomplete"), "a cut table: blocked")
        require(failed([]) == R.FailedLaunch(result: 49, blocked: nil), "an empty table with a failed host: the failure stands")

        // ---- the engine's text, end to end (the file comes from the C table below)
        if CommandLine.arguments.count > 1, let text = try? String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8) {
            let table = R.parse(text)
            require(table.complete && table.untracked == 0, "the C table's own text is complete")
            let v = R.verdict(table, places: places, grace: 10) { hostDone }
            if case let .end(status, file, lived) = v {
                require(status == 0xC0000005 && file == "dyinglightgame.exe" && lived > 2.9 && lived < 3.3,
                        "the C table's report of the 32FEAT processes ends the session with c0000005 after 3 s (\(v))")
            } else {
                require(false, "the C table's report of the 32FEAT processes ends the session (\(v))")
            }
        }
        exit(failures == 0 ? 0 : 1)
    }
}
'''

# ------------------------------------------------------------------ 2. C: the child table
c_table = r'''
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
typedef unsigned short WCHAR;
typedef struct { unsigned short Length; unsigned short MaximumLength; WCHAR *Buffer; } UNICODE_STRING;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
/* round 668: the child table asks which process spawns (ios_child_slot_take marks a crash uploader's parent) */
static void *harness_spawner_peb;
void *ios_jit_current_peb(void) { return harness_spawner_peb; }
''' + table + r'''
static int failed;
static void expect(int cond, const char *what) { printf("%s: %s\n", cond ? "PASS" : "FAIL", what); if (!cond) failed++; }
static int spawn_w(const WCHAR *wide, size_t n)
{
    static WCHAR buf[600];
    UNICODE_STRING u;
    memcpy(buf, wide, n * sizeof(WCHAR));
    u.Length = (unsigned short)(n * sizeof(WCHAR)); u.MaximumLength = u.Length; u.Buffer = buf;
    return ios_child_slot_take(&u, NULL);
}
static int spawn(const char *path)
{
    WCHAR wide[600];
    size_t n = strlen(path), i;
    for (i = 0; i < n; i++) wide[i] = (unsigned char)path[i];
    return spawn_w(wide, n);
}
static void *peb_of(int n) { return (void *)(uintptr_t)(0x10000 + 0x1000 * n); }
/* a child that registered with the server (bound its PEB) */
static int start(const char *path, int n)
{
    int slot = spawn(path);
    ios_child_slot_current = slot;
    ios_child_slot_bind_peb(peb_of(n));
    ios_child_slot_current = -1;
    return slot;
}
/* what process_exit_wrapper does for a child */
static void finish_child(int n, int status)
{
    ios_child_slot_exited(peb_of(n));
    if (!ios_child_slot_note_exit(peb_of(n), status)) { printf("FAIL: the note found no slot for peb %d\n", n); failed++; }
}
static void age_ended(const char *needle, double ended_ago, double lived)
{
    unsigned i;
    for (i = 0; i < ios_child_ended_count && i < IOS_CHILD_ENDED; i++)
        if (strstr(ios_child_ended[i].path, needle))
        {
            ios_child_ended[i].ended_at = ios_child_now() - ended_ago;
            ios_child_ended[i].started = ios_child_ended[i].ended_at - lived;
        }
}
static int count_lines(const char *text, char kind)
{
    int n = 0;
    const char *p = text;
    while (*p) { if (p[0] == kind && p[1] == '\t' && (p == text || p[-1] == '\n')) n++; p = strchr(p, '\n'); if (!p) break; p++; }
    return n;
}
int main(int argc, char **argv)
{
    static char text[32768];
    char small[96];
    int lines, i, s_host, s_con, s_game, s_helper;
    FILE *f;

    expect(madeira_child_report(text, sizeof text) == 0 && text[0] == 0, "an empty table: no lines");

    /* the processes of a Dock session (32FEAT): the host, its console host, the game */
    s_host = start("C:\\windows\\system32\\dockhost.exe", 1);
    s_con = start("C:\\windows\\system32\\conhost.exe", 2);
    s_game = start("C:\\Program Files (x86)\\Steam\\steamapps\\common\\Dying Light\\DyingLightGame.exe", 3);
    s_helper = start("C:\\Games\\X\\CrashReportClient.exe", 4);
    lines = madeira_child_report(text, sizeof text);
    expect(lines == 4 && count_lines(text, 'R') == 4 && count_lines(text, 'E') == 0, "four running processes: four R lines");
    expect(strstr(text, "R\t0\t") && strstr(text, "\tC:\\Program Files (x86)\\Steam\\steamapps\\common\\Dying Light\\DyingLightGame.exe\n"),
           "an R line: the helper flag, the seconds since the start and the image path as it was spawned");
    expect(strstr(text, "R\t1\t") && strstr(text, "CrashReportClient.exe"), "the helper flag is set by the file-name rule");

    /* round 668 (G2 S3; Enshrouded 9DE6YV): the game starts ITSELF as a crash uploader, then ends with 42; the uploader ends with 0 */
    {
        static char t2[8192];
        WCHAR img[300], cmd[400];
        UNICODE_STRING ui, uc;
        const char *game = "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Enshrouded\\enshrouded.exe";
        const char *line = "\"C:/Program Files (x86)/Steam/steamapps/common/Enshrouded/enshrouded.exe\" --upload-dump \"C:/x/crash.dmp\"";
        size_t k, ni = strlen(game), nc = strlen(line);
        int s_ens = start(game, 7), s_up;
        for (k = 0; k < ni; k++) img[k] = (unsigned char)game[k];
        for (k = 0; k < nc; k++) cmd[k] = (unsigned char)line[k];
        ui.Length = ui.MaximumLength = (unsigned short)(ni * sizeof(WCHAR)); ui.Buffer = img;
        uc.Length = uc.MaximumLength = (unsigned short)(nc * sizeof(WCHAR)); uc.Buffer = cmd;
        harness_spawner_peb = peb_of(7);
        s_up = ios_child_slot_take(&ui, &uc);
        harness_spawner_peb = NULL;
        ios_child_slot_current = s_up; ios_child_slot_bind_peb(peb_of(8)); ios_child_slot_current = -1;
        expect(ios_child_slots[s_up].reporter == 1 && ios_child_slots[s_ens].started_reporter == 1,
               "an --upload-dump child is a helper and marks the process that started it");
        finish_child(7, 0x2a); finish_child(8, 0);
        madeira_child_report(t2, sizeof t2);
        expect(strstr(t2, "E\t4\t2a\t") != NULL, "the game's E line: helper field 4 (started a crash reporter), status 2a");
        expect(strstr(t2, "E\t1\t0\t") != NULL, "the uploader's E line: a helper, status 0");
        {
            UNICODE_STRING plain; WCHAR pw[64]; const char *pl = "\"C:/Games/crash report tool/game.exe\" -windowed";
            size_t m = strlen(pl);
            for (k = 0; k < m; k++) pw[k] = (unsigned char)pl[k];
            plain.Length = plain.MaximumLength = (unsigned short)(m * sizeof(WCHAR)); plain.Buffer = pw;
            expect(!ios_child_cmdline_reporter(&plain) && !ios_child_cmdline_reporter(NULL),
                   "words in the program path, or no command line, never make a reporter");
        }
        ios_child_slot_release(s_ens); ios_child_slot_release(s_up);
        /* take the two out of the ring again so the counts below are those of the 32FEAT processes */
        ios_child_ended_count -= 2;
        memset(&ios_child_ended[ios_child_ended_count % IOS_CHILD_ENDED], 0, sizeof(ios_child_ended[0]));
        memset(&ios_child_ended[(ios_child_ended_count + 1) % IOS_CHILD_ENDED], 0, sizeof(ios_child_ended[0]));
    }

    /* build 580 (Crash Bandicoot N. Sane Trilogy 3CH670): "crash" at the start of a game's name does not make it a crash reporter */
    {
        /* every helper name found in the 1421 intake logs, and the common ones of other engines (lower case, as stored) */
        static const char *const helpers[] = { "crashpad_handler.exe", "crashpad_handler.dll", "unitycrashhandler64.exe", "unitycrashhandler32.exe",
            "steamerrorreporter64.exe", "steamerrorreporter.exe", "crs-handler.exe", "rockstarerrorhandler.exe", "socialclubhelper.exe",
            "rockstarsteamhelper.exe", "crashreportclient.exe", "ue4crashreportclient.exe", "crash_reporter.exe", "crashreporter.exe",
            "crash.exe", "foo_crash.exe", "crashpad.exe", "crash_service.exe", "crashservice.exe", "crash-sender.exe", "crashsender1403.exe",
            "crashrpt.exe", "crashdump.exe", "crashdumper.exe", "crashlogger.exe", "crashmonitor.exe", "crashuploader.exe", "crash handler.exe",
            "steamwebhelper.exe", "chrome_helper.exe", "bugreporter.exe", "eacrashreporter.exe", "webhelper.exe", "gamehelper.exe", "errorhandler.exe" };
        static const char *const games[] = { "crashbandicootnsanetrilogy.exe", "crashlands.exe", "crashteamracingnitrofueled.exe", "crashday.exe",
            "crashbash.exe", "crashdive.exe", "crashforce.exe", "crash bandicoot.exe", "crash_bandicoot_n._sane_trilogy.exe", "dyinglightgame.exe",
            "game.exe", "cultofthelamb.exe", "bluecrashes.exe", "launcher.exe", "dockhost.exe", "conhost.exe" };
        unsigned k;
        for (k = 0; k < sizeof helpers / sizeof helpers[0]; k++)
        {
            char msg[128];
            snprintf(msg, sizeof msg, "%s is still a helper", helpers[k]);
            expect(ios_child_is_helper(helpers[k]), msg);
        }
        for (k = 0; k < sizeof games / sizeof games[0]; k++)
        {
            char msg[128];
            snprintf(msg, sizeof msg, "%s is not a helper", games[k]);
            expect(!ios_child_is_helper(games[k]), msg);
        }
    }

    /* the game ends with c0000005 on its boot thread: the status is kept even after the slot is released */
    finish_child(3, (int)0xC0000005u);
    lines = madeira_child_report(text, sizeof text);
    expect(lines == 4 && count_lines(text, 'E') == 1 && count_lines(text, 'R') == 3, "an ended process moves from R to E (no line twice)");
    expect(strstr(text, "E\t0\tc0000005\t") && strstr(text, "\tC:\\Program Files (x86)\\Steam\\steamapps\\common\\Dying Light\\DyingLightGame.exe\n"),
           "the E line carries the status in hex and the path");
    ios_child_slot_release(s_game);
    lines = madeira_child_report(text, sizeof text);
    expect(lines == 3 + 1 && count_lines(text, 'E') == 1 && strstr(text, "E\t0\tc0000005\t"), "the ring keeps the status after the boot thread released the slot");
    { char names[256]; expect(madeira_live_user_processes(names, sizeof names) == 0, "madeira_live_user_processes is as it was: the host, its console host and the helper do not count, the ended game neither"); }
    /* a second note for the same process, or one for a PEB the table does not know, changes nothing */
    expect(ios_child_slot_note_exit(peb_of(3), 7) == 0 && ios_child_slot_note_exit(peb_of(99), 7) == 0 && ios_child_slot_note_exit(NULL, 7) == 0,
           "the note says 0 for a PEB no slot holds (the caller logs it for an error status)");
    expect(madeira_child_report(text, sizeof text) == 4 && count_lines(text, 'E') == 1, "an unknown PEB, NULL and a process that already ended add nothing");

    /* the rest of the session ends: the host and its console host with 0 */
    finish_child(1, 0); finish_child(2, 0);
    ios_child_slot_release(s_host); ios_child_slot_release(s_con);
    expect(madeira_child_report(text, sizeof text) == 4 && count_lines(text, 'E') == 3, "three ended");
    /* age them as in the log: the game lived 3.1 s and ended 12 s ago, the host and its console host ended 5 s ago */
    age_ended("Dying", 12.0, 3.1);
    age_ended("dockhost", 5.0, 100.0);
    age_ended("conhost", 5.0, 100.0);
    ios_child_slot_release(s_helper);
    if (argc > 1)
    {
        madeira_child_report(text, sizeof text);
        f = fopen(argv[1], "w");
        if (f) { fputs(text, f); fclose(f); }
    }

    /* the text is cut, never overrun */
    expect(madeira_child_report(small, sizeof small) >= 0 && strlen(small) < sizeof small, "a small buffer is never overrun");
    expect(strstr(small, "T\n") != NULL, "a cut report ends with the T mark");
    expect(madeira_child_report(text, 8) >= 0 && strlen(text) < 8, "a tiny buffer is never overrun");
    expect(madeira_child_report(NULL, 100) == 0 && madeira_child_report(text, 4) == 0, "no buffer or a smaller one than a mark: nothing written");

    /* a path with unprintable characters and a tab is made printable; long paths are cut */
    {
        WCHAR odd[] = { 'C', ':', '\\', 0x00e9, 'x', '\t', 'y', '.', 'e', 'x', 'e' };
        int slot = spawn_w(odd, ARRAY_SIZE(odd));
        WCHAR wide[400];
        int j, slot2;
        expect(strchr(ios_child_slots[slot].path, '\t') == NULL && strstr(ios_child_slots[slot].path, "C:\\?x?y.exe"), "unprintable characters and tabs become '?'");
        ios_child_slot_release(slot);
        for (j = 0; j < 400; j++) wide[j] = 'a';
        slot2 = spawn_w(wide, 400);
        expect(strlen(ios_child_slots[slot2].path) == IOS_CHILD_PATH - 1, "a path longer than the field is cut to fit, terminated");
        ios_child_slot_release(slot2);
    }

    /* the Crash Bandicoot session of 3CH670: the game ends with c0000005 and is seen as the game (helper flag 0) in the report */
    {
        int s_cb = start("C:\\Program Files (x86)\\Steam\\steamapps\\common\\Crash Bandicoot - N Sane Trilogy\\CrashBandicootNSaneTrilogy.exe", 5);
        lines = madeira_child_report(text, sizeof text);
        {
            const char *cb = strstr(text, "CrashBandicootNSaneTrilogy.exe");
            const char *ls = cb;
            while (ls && ls > text && ls[-1] != '\n') ls--;
            expect(cb && ls && !strncmp(ls, "R\t0\t", 4), "a running Crash Bandicoot is an R line with the helper flag 0");
        }
        { char names[256]; expect(madeira_live_user_processes(names, sizeof names) == 1 && strstr(names, "crashbandicoot"),
                                  "madeira_live_user_processes counts the running Crash Bandicoot as a program of the session"); }
        finish_child(5, (int)0xC0000005u);
        lines = madeira_child_report(text, sizeof text);
        expect(strstr(text, "E\t0\tc0000005\t") && strstr(strstr(text, "E\t0\tc0000005\t"), "CrashBandicootNSaneTrilogy.exe"),
               "its end is an E line with the helper flag 0 and c0000005 (DockGameEnd.verdict now sees it)");
        ios_child_slot_release(s_cb);
    }

    /* the ring: the last IOS_CHILD_ENDED ends, in order, however many */
    {
        int k;
        char name[64];
        for (k = 0; k < IOS_CHILD_ENDED + 20; k++)
        {
            int slot;
            snprintf(name, sizeof name, "C:\\Games\\X\\p%d.exe", k);
            slot = start(name, 100 + k);
            finish_child(100 + k, k);
            ios_child_slot_release(slot);
        }
        expect(ios_child_ended_count >= (unsigned)(IOS_CHILD_ENDED + 20), "more ends than the ring holds");
        madeira_child_report(text, sizeof text);
        /* 3 earlier ends + 84 = 87; the ring keeps the last 64: p20 ... p83 */
        expect(!strstr(text, "\\p0.exe") && !strstr(text, "\\p19.exe") && strstr(text, "\\p20.exe") && strstr(text, "\\p83.exe"), "only the last IOS_CHILD_ENDED are kept");
        expect(count_lines(text, 'E') == IOS_CHILD_ENDED, "exactly IOS_CHILD_ENDED E lines");
        expect(strstr(text, "\\p20.exe\n") < strstr(text, "\\p83.exe\n"), "oldest first");
    }

    /* spawns past the table are reported */
    for (i = 0; i < IOS_CHILD_SLOTS * 2; i++) spawn("C:\\Games\\X\\Worker.exe");
    madeira_child_report(text, sizeof text);
    expect(count_lines(text, 'U') == 1, "a U line for spawns the table could not track");
    return failed ? 1 : 0;
}
'''

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / 'table.c').write_text(c_table)
    exe = tmp / 'table'
    r = subprocess.run([CC, '-std=gnu11', '-Wall', '-Werror', '-Wno-unused-function', '-fsanitize=address,undefined', '-o', str(exe), str(tmp / 'table.c')],
                       capture_output=True, text=True)
    report_file = tmp / 'report.txt'
    if r.returncode:
        sys.stdout.write(r.stderr[-3000:])
        require(False, 'the child table compiles')
    else:
        env_vars = dict(os.environ, ASAN_OPTIONS='symbolize=0')
        r = subprocess.run([str(exe), str(report_file)], capture_output=True, text=True, env=env_vars)
        sys.stdout.write(r.stdout)
        if r.returncode:
            sys.stdout.write(r.stderr[-2000:])
            failures += 1
    # the Swift rules, with the starting screen's classification
    (tmp / 'screen.swift').write_text('import Foundation\n' + screen_rules)
    (tmp / 'rules.swift').write_text(rules_src)
    (tmp / 'main.swift').write_text(swift)
    sexe = tmp / 'rules'
    r = subprocess.run([SWIFTC, '-parse-as-library', '-o', str(sexe), str(tmp / 'screen.swift'), str(tmp / 'rules.swift'), str(tmp / 'main.swift')],
                       capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stderr[-3000:])
        require(False, 'the Swift rules compile')
    else:
        args = [str(sexe)] + ([str(report_file)] if report_file.exists() else [])
        r = subprocess.run(args, capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode:
            sys.stdout.write(r.stderr[-2000:])
            failures += 1

# ------------------------------------------------------------------ 3. C: the bridge's wine_session_dock_game_ended
start_i = bridge.index('static volatile int g_wine_main_returned = 0;')
end_i = bridge.index('/* Export MADEIRA_DOCS_DIR before main(), while HOME is still the app container.')
exit_start = bridge.index('static uint64_t g_launch_exit = 0;')
exit_end = bridge.index('static char *g_prefix_path = NULL;')
end_start = bridge.index('/* What the boot thread does after __wine_main: the session is over, stop the wineserver.')
end_end = bridge.index('int wine_process_start(const char *prefix_path) {')
c_end = r'''
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
static pthread_t g_wine_thread;
static volatile int g_wine_running = 0;
volatile int g_madeira_srv_fgetpath = 0, g_madeira_srv_eco_follow = 0, g_madeira_srv_direct = 0, g_madeira_srv_idle_us = 0, g_madeira_srv_log_all = 0;
static int g_stops;
static int g_wine_exit_code = 0;   /* wine_process_exit_code()'s plain global (the boot thread copies the thread-local status into it) */
static int g_gl_love_hint_set;   /* round 632 (OpenGL): bcd_gl_session_setup's LOVE hint, defined elsewhere in the bridge; the session end drops it */
static int g_kk_cache_dir_set, g_kk_cache_size_set;   /* KosmicKrisp: the shader cache variables bcd_vulkan_session_setup set; the session end drops them */
int g_wineserver_desktop_shutdown;   /* the desktop Stop flag (WineServerBridge.m; native Duo interface): idle, so the session end runs as always */
_Thread_local volatile int wine_ios_exit_code = 0;
void wineserver_stop(void) { g_stops++; }
static int g_japanese_ends;   /* round 660 (U2): the session end puts back LC_ALL and LANG as before the Japanese locale (BCDJapanese.c) */
void bcd_japanese_session_end(void) { g_japanese_ends++; }
void wine_session_note_launch_exit(int status);
int wine_launched_exit_stuck(int32_t *code, double *seconds);
void wine_session_abandon(void);
int wine_session_dock_game_ended(int32_t status);
int wine_crash_exit_status(uint32_t *status);
''' + bridge[exit_start:exit_end] + bridge[start_i:end_i] + bridge[end_start:end_end] + r'''
static int failed;
static void expect(int cond, const char *what) { printf("%s: %s\n", cond ? "PASS" : "FAIL", what); if (!cond) failed++; }
static void new_session(void)
{
    g_wine_main_returned = 0; g_launch_exit_claim = 0; g_launch_exit_seen = 0; g_launch_exit_boot = 0;
    g_launch_exit_code = 0; g_launch_exit_ns = 0; g_session_end_claim = 0; g_wine_running = 1; g_stops = 0;
    wine_exit_status_reset();
}
int main(void)
{
    uint32_t status = 0;
    int32_t code = -1;
    double seconds = -1;
    g_wine_thread = pthread_self();

    /* no session running: nothing */
    g_wine_running = 0; g_stops = 0; g_session_end_claim = 0;
    expect(wine_session_dock_game_ended((int32_t)0xC0000005u) == 0 && g_stops == 0 && !wine_crash_exit_status(&status), "no session running: nothing happens");

    /* Dying Light 32FEAT: the game's status becomes the session's exit status and the end work runs */
    new_session();
    setenv("MADEIRA_WER", "1", 1); setenv("MADEIRA_KEEP_ME", "1", 1); g_madeira_srv_direct = 2;
    expect(!wine_crash_exit_status(&status), "before: no exit status");
    expect(wine_session_dock_game_ended((int32_t)0xC0000005u) == 1, "the session ends");
    expect(g_stops == 1 && g_wine_running == 0, "the wineserver is stopped and the running flag cleared (the library's finish() follows)");
    expect(wine_crash_exit_status(&status) == 1 && status == 0xC0000005u, "the library's exit report and auto-tune read the game's status (c0000005)");
    expect(!getenv("MADEIRA_WER") && getenv("MADEIRA_KEEP_ME") && g_madeira_srv_direct == 0, "the per-launch switches are cleared, nothing else");
    expect(wine_session_dock_game_ended((int32_t)0xC0000409u) == 0 && g_stops == 1, "a second call does nothing (the end work runs once)");
    expect(wine_crash_exit_status(&status) == 1 && status == 0xC0000005u, "and the first status stays");
    expect(!wine_launched_exit_stuck(&code, &seconds), "not 'stuck' afterwards");
    wine_session_end();
    expect(g_stops == 1, "a boot thread that returns late does not run the end work again");

    /* an exit status that was already recorded is not replaced */
    new_session();
    wine_launched_process_did_exit((int)0xC0000409u);
    expect(wine_session_dock_game_ended((int32_t)0xC0000005u) == 1 && wine_crash_exit_status(&status) && status == 0xC0000409u,
           "a status the initial program already left stays");

    /* the breakpoint exit and a negative exit code are recorded too */
    new_session();
    expect(wine_session_dock_game_ended((int32_t)0x80000003u) == 1 && wine_crash_exit_status(&status) && status == 0x80000003u, "0x80000003 is recorded");
    new_session();
    expect(wine_session_dock_game_ended(-1) == 1 && wine_crash_exit_status(&status) && status == 0xFFFFFFFFu, "-1 is recorded");
    /* a new session forgets it */
    new_session();
    expect(!wine_crash_exit_status(&status), "a new session starts without an exit status");
    return failed ? 1 : 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    cp = Path(tmp) / 'end.c'
    cp.write_text(c_end)
    exe = Path(tmp) / 'end'
    r = subprocess.run([CC, '-std=gnu11', '-Wall', '-Werror', '-o', str(exe), str(cp), '-lpthread'], capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stderr[-3000:])
        require(False, 'the bridge\'s Session end section compiles')
    else:
        r = subprocess.run([str(exe)], capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode:
            sys.stdout.write(r.stderr[-2000:])
            failures += 1

# ------------------------------------------------------------------ 4. auto-tune: the rules and the log
FIX = root / 'tests/fixtures/autotune'
fixture_dl = FIX / 'dying-light-dock-game-end-2026-10-21.log'
require(fixture_dl.exists(), 'the fixture (32FEAT) is there')
if SWIFTC and fixture_dl.exists():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        exe = tmp / 'replay'
        b = subprocess.run([SWIFTC, '-O', '-parse-as-library', '-swift-version', '5', '-o', str(exe), str(app / 'AutoTuneCore.swift'),
                            str(app / 'AutoTuneRules.generated.swift'), str(root / 'tests/host/autotune_replay.swift')], capture_output=True, text=True)
        if b.returncode:
            sys.stdout.write(b.stderr[-3000:])
            require(False, 'the auto-tune replay compiles')
        else:
            def replay(name, lines, end):
                p = tmp / (name + '.log')
                p.write_text(lines)
                r = subprocess.run([str(exe), '--end', json.dumps(end), str(p)], capture_output=True, text=True)
                return json.loads(r.stdout.splitlines()[0]) if r.stdout.strip() else {}
            dl = fixture_dl.read_text()
            crash = {'crashStatus': 3221225477, 'presents': 0, 'seconds': 80}
            a = replay('a', dl, crash)
            require(a.get('outcome') == 'crashed', 'auto-tune sees the Dock session as crashed when the library hands it the game\'s status (outcome %s)' % a.get('outcome'))
            require(a.get('matched') == ['locale-en-us-ansi', 'dock-game-died-session-open'] and a.get('next') == ['env.LC_ALL = en_US.UTF-8'],
                    'Dying Light: the locale experiment stays the best match, the hang rule comes after it (%s)' % a.get('matched'))
            nostatus = replay('a2', dl, {})
            require(nostatus.get('outcome') == 'crashed', 'and from the log alone (an old build) the session also reads as crashed')
            b2 = replay('b', dl + '[12:00:30.000] [INFO] [dock-game-end] dyinglightgame.exe ended with status 0xc0000005 after 3 s, the host finished and nothing of the game runs: ending the session\n', crash)
            require(b2.get('matched') == ['locale-en-us-ansi'], 'a log that shows the new path ran does not match the hang rule (%s)' % b2.get('matched'))
            no_locale = ''.join(l for l in dl.splitlines(True) if 'type=11 id=1254' not in l)
            c2 = replay('c', no_locale, {'killed': True})
            require(c2.get('matched') == ['dock-game-died-session-open'] and c2.get('status') == 'known',
                    'a Dock game that died without another rule: "known", fixed in 579, update BCD (%s %s)' % (c2.get('matched'), c2.get('status')))
            no_over = ''.join(l for l in no_locale.splitlines(True) if 'launch-game-ended=1' not in l)
            d2 = replay('d', no_over, {'killed': True})
            require('dock-game-died-session-open' not in d2.get('matched', []), 'without the host\'s "game ended" the rule does not match')
            no_exit = ''.join(l for l in no_locale.splitlines(True) if 'process_exit_wrapper(-10737' not in l)
            e2 = replay('e', no_exit, {'killed': True})
            require('dock-game-died-session-open' not in e2.get('matched', []), 'without a process that ended with an error the rule does not match')

            # a Dock launch that failed with no game (Spec Ops NEXHHM, build 579)
            fixture_fl = FIX / 'spec-ops-the-line-dock-launch-failed-2026-10-21.log'
            require(fixture_fl.exists(), 'the fixture (NEXHHM) is there')
            if fixture_fl.exists():
                fl = fixture_fl.read_text()
                f1 = replay('f1', fl, {'killed': True})
                require(f1.get('matched') == ['dock-launch-failed-session-open'] and f1.get('status') == 'known',
                        'a Dock session whose host failed and no game ran: "known", fixed in 580, update BCD (%s %s)' % (f1.get('matched'), f1.get('status')))
                f2 = replay('f2', fl + '[12:00:30.000] [INFO] [dock-game-end] the host reported the launch failed (code 49) and no game process ran: ending the session\n', {'killed': True})
                require('dock-launch-failed-session-open' not in f2.get('matched', []), 'a log that shows the new path ran does not match the rule')
                f3 = replay('f3', fl + '[12:00:30.000] [INFO] [dock-report] launch-game-running=1\n', {'killed': True})
                require('dock-launch-failed-session-open' not in f3.get('matched', []), 'a game that ran is the crash rule\'s, not this one')
                f4 = replay('f4', fl.replace('probe-result=49', 'probe-result=0'), {'killed': True})
                require('dock-launch-failed-session-open' not in f4.get('matched', []), 'a host that finished well does not match')
                f5 = replay('f5', ''.join(l for l in fl.splitlines(True) if '[dock-report] probe-result=' not in l), {'killed': True})
                require('dock-launch-failed-session-open' not in f5.get('matched', []), 'without the host\'s result the rule does not match')
                f6 = replay('f6', fl + '[frontend] returned to library\n', {'killed': True})
                require('dock-launch-failed-session-open' not in f6.get('matched', []), 'a session that returned to the library on its own does not match')

print('check-dock-game-end: ' + ('PASS' if failures == 0 else 'FAIL (%d)' % failures))
sys.exit(1 if failures else 0)
