#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[msgbox-origin] / [pf-xmmi64] in the wine submodule: log which CPU check Burnout Paradise fails.

The user32 hook runs in i386 builds only (the 64-bit user32.dll BCD ships is a committed binary) and caps at 4 boxes
per process; the wow64 hook logs once and only when feature 10 answers FALSE; the return value of
wow64_NtWow64IsProcessorFeaturePresent is unchanged. The build runs this check.
"""
from pathlib import Path
import sys
root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


mb = root / "wine/dlls/user32/msgbox.c"
sc = root / "wine/dlls/wow64/syscall.c"
if mb.is_file() and sc.is_file():
    m = mb.read_text()
    check("user32: the i386 scan, 4 boxes at most, page faults caught, called once from MessageBoxIndirectW",
          "#ifdef __i386__\n/* madeira-bcd: [msgbox-origin]" in m and "> 4) return" in m and "__EXCEPT_PAGE_FAULT" in m
          and m.count("madeira_msgbox_origin( msgbox );") == 1 and m.count("static void madeira_msgbox_origin") == 2)
    # the 64-bit user32.dll is a committed binary nothing builds from this source, so the #else stays an empty function and
    # says why (a scan there would be dead code)
    check("user32: outside i386 an empty function that says why (the shipped 64-bit user32.dll is a committed binary)",
          "a committed binary that\n * no step builds from this source" in m and "static void madeira_msgbox_origin( const MSGBOXPARAMSW *mb ) { }" in m)
    s = sc.read_text()
    check("wow64: logs once, only for PF_XMMI64 FALSE, returns the same value",
          "if (!ret && feature == PF_XMMI64_INSTRUCTIONS_AVAILABLE)" in s and "InterlockedExchange( &told, 1 )" in s
          and "    return ret;\n}" in s
          and "BOOLEAN ret = pBTCpuIsProcessorFeaturePresent && pBTCpuIsProcessorFeaturePresent( feature );" in s)
else:
    print("SKIP: no wine sources (check out the submodule)")
wf = (root / "build/obj/build-definition.txt").read_text()
check("the build runs this check", "python3 tests/host/check-cpu-error-diag.py" in wf)
print("PASS: cpu error diag" if ok else "FAILED: cpu error diag")
sys.exit(0 if ok else 1)
