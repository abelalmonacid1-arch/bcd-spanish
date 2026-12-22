#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Wine's msvcrt says which step of its DLL_PROCESS_ATTACH failed (round 624, agent E2 S13; log only).

Guacamelee Gold (0P65SX), Hitman: Contracts (KBBQJK) and Guacamelee STCE (DDFJM7, DNWRXA) end with '"msvcrt.dll" failed to initialize'.
Checks, on the committed wine/dlls/msvcrt/main.c (when checked out): the two ERR lines sit right before the FALSE returns they explain
(HeapCreate, and the first line of the "C" locale failure branch), and the file compiles for i686.
"""
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + detail) if (detail and not cond) else ''))
    ok = ok and bool(cond)


HEAP = """  case DLL_PROCESS_ATTACH:
    msvcrt_init_exception(hinstDLL);
    if(!msvcrt_init_heap()) {
        ERR("msvcrt: HeapCreate failed, error %lu\\n", GetLastError());   /* madeira-bcd: msvcrt init diag */
        return FALSE;
    }
"""
LOCALE = """    msvcrt_init_mt_locks();
    if(!msvcrt_init_locale()) {
        ERR("msvcrt: _create_locale(\\"C\\") failed, ACP %u OEMCP %u error %lu\\n", GetACP(), GetOEMCP(), GetLastError());   /* madeira-bcd: msvcrt init diag */
        msvcrt_free_locks();
"""

wine = root / 'wine'
main_c = wine / 'dlls/msvcrt/main.c'
if main_c.is_file():
    committed = main_c.read_text()
    check('HeapCreate: the ERR line comes before the same return FALSE', committed.count(HEAP) == 1)
    check('the "C" locale: the ERR line is the first line of the existing failure branch', committed.count(LOCALE) == 1)
    check('nothing else carries the marker', committed.count('madeira-bcd: msvcrt init diag') == 2)
    tc = root / 'toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin/i686-w64-mingw32-clang'
    if tc.exists():
        cc = subprocess.run([str(tc), '-fsyntax-only', '-O2', '-Wall', '-D__WINESRC__', '-D_CRTIMP=', '-D_MSVCR_VER=0',
                             '-I' + str(wine / 'dlls/msvcrt'), '-I' + str(wine / 'build-macos/include'), '-I' + str(wine / 'include'),
                             '-I' + str(wine / 'include/msvcrt'), str(main_c)], capture_output=True, text=True)
        check('the file compiles for i686 (-Wall)', cc.returncode == 0 and ' warning' not in cc.stderr, cc.stderr[-1500:])
    else:
        print('note: no llvm-mingw in this tree; the compile runs in the full tree')
else:
    print('SKIP: no wine sources (check out the submodule)')

wf = (root / 'build/obj/build-definition.txt').read_text()
check('CI runs this check', 'python3 tests/host/check-msvcrt-initdiag.py' in wf)
print('PASS' if ok else 'FAIL')
raise SystemExit(0 if ok else 1)
