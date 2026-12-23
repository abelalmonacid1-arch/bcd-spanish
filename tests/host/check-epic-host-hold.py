#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.BCD_EPIC_HOST_START: an Epic game's signed-in start keeps BCD Host as its first program (opt-in); no device.

BCDEpic.applyLaunch (BCDEpicStart.swift, right after the first LibraryEntry.configureLaunch on the main thread) sets MADEIRA_EXE and MADEIRA_ARGS to
BCD Host (bcdhost.exe --epic). LibraryEntry.applyEnvironment() then runs configureLaunch() AGAIN on the launch worker, which sets both back to the
game's own program. So in builds 590 to 597 no Epic game ever started through the host: all twelve Epic sessions of the logs of 2026-10-23/24 print
"[bcd-host] no report", and their argv[1] is the game's exe with Epic's public arguments only ("-epicapp=... -epicenv=Prod -EpicPortal -epiclocale=en";
no -AUTH_* arguments). BioShock Infinite from the Epic store (linked to EOSSDK-Win32-Shipping.dll) ended itself with ExitProcess(1) 1.5-3 s after the
start in eight logs; the sign-in is the first suspect. With env.BCD_EPIC_HOST_START = 1 in the game's own config, startThroughHost holds the host's two
values and applyEnvironment sets them again right after its configureLaunch (once). Off (the default, no game but BioShock Infinite's list sets it) nothing
is held and the start is exactly what builds 590 to 597 did.

  * the hold's code (between "epic-host-hold:begin" and ":end" in Library.swift) is compiled on the host with swiftc and run: no hold leaves
    MADEIRA_EXE and MADEIRA_ARGS as they are; a hold for the entry sets both once and is spent; a hold for another entry sets nothing and is spent; a clear
    spends it; a later hold replaces an earlier one.
Needs python3; the run needs swiftc.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + detail) if (detail and not cond) else ''))
    ok = ok and bool(cond)


library = (R / 'app/Madeira/Library.swift').read_text()

# ------------------------------------------------------------------ the hold's code, compiled
swiftc = shutil.which('swiftc')
b = library.index('// epic-host-hold:begin')
e = library.index('// epic-host-hold:end')
snippet = library[b:e]
HARNESS = '''import Foundation
struct LibraryEntry {
''' + snippet + '''
}
func env(_ n: String) -> String? { getenv(n).map { String(cString: $0) } }
var failed = 0
func T(_ c: Bool, _ what: String, line: Int = #line) { if !c { print("FAIL line \\(line): \\(what)"); failed += 1 } }
let a = UUID(), b = UUID()
setenv("MADEIRA_EXE", "C:\\\\game\\\\g.exe", 1); setenv("MADEIRA_ARGS", "-epicapp=x", 1)
// nothing held: untouched
LibraryEntry.restoreEpicHostStart(for: a)
T(env("MADEIRA_EXE") == "C:\\\\game\\\\g.exe" && env("MADEIRA_ARGS") == "-epicapp=x", "no hold leaves both as they are")
// a hold for this entry: set once, spent
LibraryEntry.holdEpicHostStart(entry: a, exe: "C:\\\\windows\\\\system32\\\\bcdhost.exe", args: "--epic")
LibraryEntry.restoreEpicHostStart(for: a)
T(env("MADEIRA_EXE") == "C:\\\\windows\\\\system32\\\\bcdhost.exe" && env("MADEIRA_ARGS") == "--epic", "the held values are set")
setenv("MADEIRA_EXE", "C:\\\\game\\\\g.exe", 1); setenv("MADEIRA_ARGS", "-epicapp=x", 1)
LibraryEntry.restoreEpicHostStart(for: a)
T(env("MADEIRA_EXE") == "C:\\\\game\\\\g.exe" && env("MADEIRA_ARGS") == "-epicapp=x", "a hold is spent by its restore: the second does nothing")
// a hold for another entry: nothing set, spent
LibraryEntry.holdEpicHostStart(entry: b, exe: "h.exe", args: "--epic")
LibraryEntry.restoreEpicHostStart(for: a)
T(env("MADEIRA_EXE") == "C:\\\\game\\\\g.exe" && env("MADEIRA_ARGS") == "-epicapp=x", "another entry's hold sets nothing")
LibraryEntry.restoreEpicHostStart(for: b)
T(env("MADEIRA_EXE") == "C:\\\\game\\\\g.exe", "...and it was spent by that restore")
// clear spends a hold
LibraryEntry.holdEpicHostStart(entry: a, exe: "h.exe", args: "--epic")
LibraryEntry.clearEpicHostStart()
LibraryEntry.restoreEpicHostStart(for: a)
T(env("MADEIRA_EXE") == "C:\\\\game\\\\g.exe" && env("MADEIRA_ARGS") == "-epicapp=x", "a cleared hold sets nothing")
// a later hold replaces an earlier one
LibraryEntry.holdEpicHostStart(entry: a, exe: "first.exe", args: "1")
LibraryEntry.holdEpicHostStart(entry: a, exe: "second.exe", args: "2")
LibraryEntry.restoreEpicHostStart(for: a)
T(env("MADEIRA_EXE") == "second.exe" && env("MADEIRA_ARGS") == "2", "the later hold wins")
// desktop form
LibraryEntry.holdEpicHostStart(entry: a, exe: "explorer.exe", args: "/desktop=shell,1280x720 \\"C:\\\\windows\\\\system32\\\\bcdhost.exe\\" --epic")
LibraryEntry.restoreEpicHostStart(for: a)
T(env("MADEIRA_EXE") == "explorer.exe" && env("MADEIRA_ARGS")!.hasSuffix("bcdhost.exe\\" --epic"), "the desktop form is set whole")
if failed == 0 { print("hold: ok") }
exit(failed == 0 ? 0 : 1)
'''
if swiftc:
    with tempfile.TemporaryDirectory(prefix='epic-hold-') as tmp:
        main = Path(tmp) / 'main.swift'
        main.write_text(HARNESS)
        exe = Path(tmp) / 'hold'
        r = subprocess.run([swiftc, '-O', '-o', str(exe), str(main)], capture_output=True, text=True)
        check('the hold\'s code compiles on the host', r.returncode == 0, r.stderr[-2500:])
        if r.returncode == 0:
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            print(run.stdout.rstrip())
            check('no hold changes nothing; a hold for the entry sets both once; another entry\'s, a cleared and a replaced hold behave', run.returncode == 0)
else:
    print('note: no swiftc; the hold\'s code was not run')
sys.exit(0 if ok else 1)
