#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""win32u's NtGdiEnumFonts cuts a face name that does not fit its LOGFONTW (wine/dlls/win32u/font.c; night round 2026-11-11, G4 S13).

FINAL FANTASY VII (2013), Steam 39140, Send Log 9J06NQ (build 634): the Qt 4 launcher passes a LOGFONTW with 32 characters and no terminator,
gdi32 hands NtGdiEnumFonts length 33 (host x25=0x21), and the memcpy of 66 bytes into the 64-byte lfFaceName aborts in the iOS SDK's fortified
memcpy ("[mach_exc] bt[1] ... NtGdiEnumFonts+0x74"; c0000026).
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


FILE = "dlls/win32u/font.c"
MARKER = "madeira-bcd: NtGdiEnumFonts face name"
FUNCTION_ANCHOR = "BOOL WINAPI NtGdiEnumFonts( HDC hdc, ULONG type, ULONG win32_compat, ULONG face_name_len,\n"
CLAMP = "    if (face_name_len > LF_FACESIZE) face_name_len = LF_FACESIZE - 1;\n"

cands = [root / "wine", Path(os.environ["WINE_SRC"]) if os.environ.get("WINE_SRC") else None, Path.home() / "madeira-bcd/wine"]
wine = next((c for c in cands if c and (c / FILE).is_file()), None)

if not wine:
    print("FAILED: no Wine tree with %s here (wine/, WINE_SRC or ~/madeira-bcd/wine)" % FILE)
    sys.exit(1)

clamped = (wine / FILE).read_text()
# the same lines without the clamp and its comment: what NtGdiEnumFonts copies without the bound
start = clamped.find("    /* " + MARKER)
src = clamped[:start] + clamped[clamped.index(CLAMP, start) + len(CLAMP):] if start >= 0 and CLAMP in clamped else clamped
with tempfile.TemporaryDirectory(prefix="madeira-enumfonts-") as tmp:
    tmp = Path(tmp)
    cc = shutil.which("cc") or shutil.which("clang")
    if not cc:
        print("skip: no C compiler here")
    else:
        # the real lines between `memset( &lf` and the end of the copy, in a function of the same shape (WCHAR / LOGFONTW as Windows has them)
        def lines_of(text):
            body = text[text.index(FUNCTION_ANCHOR):]
            body = body[body.index("    memset( &lf, 0, sizeof(lf) );\n"):]
            return body[:body.index("    fe.hdc")]

        harness = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint16_t WCHAR; typedef uint32_t ULONG; typedef int BOOL;
#define LF_FACESIZE 32
typedef struct { int32_t lfHeight, lfWidth, lfEscapement, lfOrientation, lfWeight; uint8_t lfItalic, lfUnderline, lfStrikeOut, lfCharSet,
                 lfOutPrecision, lfClipPrecision, lfQuality, lfPitchAndFamily; WCHAR lfFaceName[LF_FACESIZE]; } LOGFONTW;
__attribute__((noinline)) int run(ULONG face_name_len, const WCHAR *face_name, ULONG charset, WCHAR *out)
{
    LOGFONTW lf;
%s    memcpy( out, lf.lfFaceName, sizeof(lf.lfFaceName) );
    return (int)face_name_len;
}
int main(int argc, char **argv)
{
    WCHAR in[80], out[LF_FACESIZE];
    unsigned n = (unsigned)atoi(argv[1]), i;
    for (i = 0; i < 80; i++) in[i] = (WCHAR)('A' + (i %% 26));
    memset(out, 0xee, sizeof(out));
    run(n, in, 0, out);
    for (i = 0; i < LF_FACESIZE; i++) printf("%%04x", out[i]);
    printf("\n");
    return 0;
}
'''
        exes = {}
        for which, text in (("unclamped", src), ("clamped", clamped)):
            (tmp / (which + ".c")).write_text(harness % lines_of(text))
            r = subprocess.run([cc, "-O2", "-D_FORTIFY_SOURCE=2", "-w", "-o", str(tmp / which), str(tmp / (which + ".c"))],
                               capture_output=True, text=True)
            exes[which] = tmp / which if r.returncode == 0 else None
            check("the %s lines compile on the host with the fortified memcpy" % which, r.returncode == 0, r.stderr)
        if all(exes.values()):
            def run(which, n):
                r = subprocess.run([str(exes[which]), str(n)], capture_output=True, text=True)
                return r.returncode, r.stdout.strip()
            o33, p33 = run("unclamped", 33), run("clamped", 33)
            check("a length of 33 aborts the lines without the clamp (the fortified memcpy, as on the phone) and survives the lines of font.c",
                  o33[0] != 0 and p33[0] == 0, (o33, p33))
            name33 = "".join("%04x" % (ord("A") + (i % 26)) for i in range(31)) + "0000"
            check("the lines of font.c keep 31 characters and the terminator of a 33-character name", p33[1] == name33, p33)
            same = all(run("unclamped", n) == run("clamped", n) and run("unclamped", n)[0] == 0 for n in (0, 5, 31, 32))
            check("a length of 0, 5, 31 or 32 copies the same bytes with and without the clamp", same,
                  [(n, run("unclamped", n), run("clamped", n)) for n in (0, 5, 31, 32)])
            check("a length of 100 is cut too", run("clamped", 100)[0] == 0 and run("clamped", 100)[1] == name33)

print("PASS: NtGdiEnumFonts keeps its face name inside the LOGFONTW" if ok else "FAILED: NtGdiEnumFonts face name")
sys.exit(0 if ok else 1)
