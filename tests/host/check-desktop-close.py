#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Windows desktop session can be closed from inside (night round 2026-11-11, A4 S1).

A Windows desktop session (the Start menu's Windows desktop) had no end: BCD's Close posts Alt+F4 into a desktop with no window to close, and
Start > Shut Down runs wineboot --end-session --shutdown, which ends with 0 and kills nothing (user32 ExitWindowsEx, wineboot.c); the desktop's
explorer and services never exit, so the player swiped BCD away (Send Logs 1MQV99, DR1MW9, C7DQPR, CPFCRJ, FQHV90, H09PJJ, J043W2, KTD3HS,
M7AMKZ, HN2342, Q6610X, C86TQF; 19 of the 85 desktop logs of the archive have a Shut Down; DR1MW9's comment: "it didn't wanna shut down").
"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
app = root / 'app/Madeira'
SWIFTC = os.environ.get('SWIFTC') or shutil.which('swiftc') or str(Path.home() / '.local/share/swiftly/bin/swiftc')
failures = 0


def require(condition, label, detail=''):
    global failures
    print(('PASS: ' if condition else 'FAIL: ') + label + (('\n      ' + str(detail)[:1500]) if (detail and not condition) else ''))
    if not condition:
        failures += 1


def block(text, header_text):
    p = text.index(header_text)
    a = text.index('{', p)
    n, b = 1, a + 1
    while n:
        n += (text[b] == '{') - (text[b] == '}')
        b += 1
    return text[p:b]


library = (app / 'Library.swift').read_text(encoding='utf-8')
rules = block(library, 'enum DesktopExitRules {')

# ------------------------------------------------------------------ 1. Swift: the rules
swift = r'''
import Foundation
var failures = 0
func require(_ condition: @autoclosure () -> Bool, _ label: String) {
    if condition() { print("PASS: " + label) } else { print("FAIL: " + label); failures += 1 }
}
typealias D = DesktopExitRules
func end(_ path: String, _ status: UInt32) -> D.End { D.End(number: 0, status: status, lived: 1, openGL: false, helper: false, path: path) }

@main struct Checks {
    static func main() {
        // ---- Start > Shut Down: wineboot.exe ending with 0 (DR1MW9 L4526-L4734)
        require(D.isShutdown(end("C:\\windows\\system32\\wineboot.exe", 0)), "DR1MW9: wineboot.exe ended with 0: Shut Down")
        require(D.isShutdown(end("C:\\windows\\system32\\WineBoot.EXE", 0)) && D.isShutdown(end("wineboot.exe", 0)), "the case and the folder do not matter")
        require(!D.isShutdown(end("C:\\windows\\system32\\wineboot.exe", 1)) && !D.isShutdown(end("C:\\windows\\system32\\wineboot.exe", 0xC0000005)),
                "wineboot.exe ending with an error is not a Shut Down")
        require(!D.isShutdown(end("C:\\windows\\system32\\explorer.exe", 0)) && !D.isShutdown(end("C:\\Games\\wineboot.exe.bak", 0))
                && !D.isShutdown(end("C:\\Games\\X\\game.exe", 0)), "no other program is a Shut Down")

        // ---- the decision table
        func v(_ asks: Int, _ ask: Double?, _ down: Double?, _ programs: Int) -> D.CloseVerdict {
            D.closeVerdict(asks: asks, sinceAsk: ask, sinceShutdown: down, programs: programs)
        }
        require(v(0, nil, nil, 0) == .wait && v(0, nil, nil, 3) == .wait, "nothing pressed: the desktop stays (a desktop nobody closed is never ended)")
        require(v(1, 0.0, nil, 0) == .wait && v(1, 1.0, nil, 0) == .wait && v(1, 1.49, nil, 0) == .wait, "Close, nothing running: Alt+F4 gets 1.5 s first")
        require(v(1, 1.5, nil, 0) == .end && v(1, 9.0, nil, 0) == .end, "1MQV99: Close, nothing of the player's runs: the session ends")
        require(v(1, 1.6, nil, 1) == .wait && v(1, 30.0, nil, 2) == .wait, "Close with a program still running: it is asked to close, the desktop stays")
        require(v(2, 1.6, nil, 1) == .end && v(3, 5.0, nil, 4) == .end, "a second Close ends the desktop although a program (or a service of the prefix) runs")
        require(v(2, 1.0, nil, 1) == .wait, "the second Close also gets its 1.5 s")
        require(v(0, nil, 1.9, 0) == .wait && v(0, nil, 0.0, 0) == .wait, "Shut Down: wineboot ended less than 2 s ago: wait")
        require(v(0, nil, 2.0, 0) == .end && v(0, nil, 3.0, 0) == .end, "DR1MW9: Shut Down confirmed, nothing runs: the session ends")
        require(v(0, nil, 3.0, 1) == .wait && v(0, nil, 7.9, 2) == .wait, "Shut Down with a program still running: it gets time to close")
        require(v(0, nil, 8.0, 1) == .end && v(0, nil, 20.0, 3) == .end, "Shut Down: 8 s later the session ends anyway")
        require(v(1, 0.2, 5.0, 0) == .end && v(1, 3.0, 2.5, 1) == .wait, "both: either path may end it")
        exit(failures == 0 ? 0 : 1)
    }
}
'''
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / 'rules.swift').write_text('import Foundation\n' + rules + '\n')
    (tmp / 'main.swift').write_text(swift)
    r = subprocess.run([SWIFTC, '-parse-as-library', '-o', str(tmp / 'rules'), str(tmp / 'rules.swift'), str(tmp / 'main.swift')],
                       capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stderr[-3000:])
        require(False, 'the Swift rules compile')
    else:
        r = subprocess.run([str(tmp / 'rules')], capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode:
            sys.stdout.write(r.stderr[-2000:])
            failures += 1


print(f'\n{"PASS" if failures == 0 else "FAIL"}: desktop close ({failures} failure(s))')
sys.exit(1 if failures else 0)
