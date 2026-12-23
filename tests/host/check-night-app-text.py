#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The notes on a game's config (GameConfigNotes in Library.swift), compiled and driven.

A line that is a program pair with no key (Fallout 3 GOTY K2J61G, YBZ3HX), an empty program swap and two settings on one line are each named; a working config gets no note.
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

notes = block(library, 'enum GameConfigNotes {')
swift = r'''
import Foundation
var failures = 0
func require(_ condition: @autoclosure () -> Bool, _ label: String) {
    if condition() { print("PASS: " + label) } else { print("FAIL: " + label); failures += 1 }
}
@main struct Checks {
    static func main() {
        let n = GameConfigNotes.notes(["FalloutLauncher.exe": "Fallout3.exe"])
        require(n == ["\"FalloutLauncher.exe=Fallout3.exe\" is a line without a key; a program swap is written env.MADEIRA_SPAWN_SWAP = FalloutLauncher.exe=Fallout3.exe (and it only changes a program that another program starts, not the one BCD starts first)"],
                "K2J61G: a pair pasted without its key is named, with the line it should be")
        require(GameConfigNotes.notes(["env.MADEIRA_SPAWN_SWAP": ""]) == ["env.MADEIRA_SPAWN_SWAP has no value; write it as env.MADEIRA_SPAWN_SWAP = launcher.exe=game.exe"]
                && GameConfigNotes.notes(["env.MADEIRA_SPAWN_SWAP": "  "]).count == 1, "YBZ3HX: an empty program swap is named")
        require(GameConfigNotes.notes(["env.MADEIRA_SPAWN_SWAP": "FalloutLauncher.exe=Fallout3.exe", "pool": "896", "env.MADEIRA_EC_HOOK_TRACE": "0", "gpu-card": "nvidia"]).isEmpty,
                "a working config says nothing (a program swap with its key, ordinary lines)")
        require(GameConfigNotes.notes(["A.EXE": "b.exe", "c.exe": "d.exe"]).count == 2 && GameConfigNotes.notes([:]).isEmpty, "the case of .exe does not matter; no pairs, no note")
        require(GameConfigNotes.notes(["env.MADEIRA_POOL_MARGIN_MB": "512 env.MADEIRA_CHILD_ARGS = Cities.exe=-noWorkshop",
                                      "swap-images": "1 swap-min-kb = 256 env.MADEIRA_FEX_AVX = 1"]).count == 2,
                "a numeric configuration value that contains another setting names its line break")
        require(GameConfigNotes.notes(["env.MADEIRA_CHILD_ARGS": "Cities.exe=-width=1024",
                                      "dxmt": "d3d11.mipClampBC=1;d3d11.dxgiMaxFrameLatency=2"]).isEmpty,
                "an equals sign in a real argument or renderer value does not trigger a note")
        exit(failures == 0 ? 0 : 1)
    }
}
'''
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / 'rules.swift').write_text('import Foundation\n' + notes + '\n')
    (tmp / 'main.swift').write_text(swift)
    r = subprocess.run([SWIFTC, '-parse-as-library', '-o', str(tmp / 'run'), str(tmp / 'rules.swift'), str(tmp / 'main.swift')], capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stderr[-3000:])
        require(False, 'the notes compile')
    else:
        r = subprocess.run([str(tmp / 'run')], capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode:
            sys.stdout.write(r.stderr[-2000:])
            failures += 1

print(f'\n{"PASS" if failures == 0 else "FAIL"}: night app text ({failures} failure(s))')
sys.exit(1 if failures else 0)
