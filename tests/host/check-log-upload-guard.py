#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""LogUpload.hasGame tells a log that holds a game from one that does not (round 624, agent N S6).

Four of the round's 227 Send Logs (RZTPBY, WMDK8B, H0TBAZ, 2FJV7P) were 1-3 KB logs of an app start with no game in them.
LogUpload.hasGame reads the first 64 KB for "[bcd] library launch" or "[dock-launch]". The function is cut out of LogUpload.swift,
compiled and run on real files.
"""
from pathlib import Path
import os, shutil, subprocess, tempfile

root = Path(__file__).resolve().parents[2]
app = root / 'app/Madeira'
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + str(detail)) if (detail and not cond) else ''))
    ok = ok and bool(cond)


up = (app / 'LogUpload.swift').read_text()
fn = up[up.index('    static func hasGame(_ url: URL) -> Bool {'):]
fn = fn[:fn.index('\n    }\n') + 7]

swiftc = shutil.which('swiftc')
if swiftc:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / 'game.txt').write_text('[10:00:00.000] [INFO] [build] v0.1.624 (624)\n' + 'x\n' * 40 + '[10:00:05.000] [INFO] [bcd] library launch Game.exe: avx=0\n')
        (t / 'dock.txt').write_text('[10:00:00.000] [INFO] [dock-launch] steam app 1234\n')
        (t / 'app.txt').write_text('[10:00:00.000] [INFO] [build] v0.1.624 (624)\n' + 'x\n' * 29)
        (t / 'late.txt').write_text('y' * 70000 + '\n[bcd] library launch Late.exe\n')
        (t / 'main.swift').write_text('import Foundation\nenum LogUpload {\n' + fn + '}\n'
                                      'for n in ["game.txt", "dock.txt", "app.txt", "late.txt", "missing.txt"] {\n'
                                      '    print(n, LogUpload.hasGame(URL(fileURLWithPath: CommandLine.arguments[1] + "/" + n)))\n}\n')
        r = subprocess.run([swiftc, '-o', str(t / 'g'), str(t / 'main.swift')], capture_output=True, text=True)
        check('hasGame compiles on the host', r.returncode == 0, r.stderr[-1500:])
        if r.returncode == 0:
            out = subprocess.run([str(t / 'g'), str(t)], capture_output=True, text=True).stdout.split('\n')
            check('a game log and a Dock log hold a game; an app-only log, a marker beyond 64 KB and a missing file do not',
                  out[:5] == ['game.txt true', 'dock.txt true', 'app.txt false', 'late.txt false', 'missing.txt false'], out)
else:
    print('skip the compiled part: no swiftc')

print('PASS: log upload guard' if ok else 'FAIL: log upload guard')
raise SystemExit(0 if ok else 1)
