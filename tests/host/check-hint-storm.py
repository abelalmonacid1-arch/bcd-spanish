#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_HINT_STORM_N (opt-in, round 626, agent U2 S5; Spelunky 2 ZR4NTC, 9BHTK8 build 623 and 8 archive logs, all iPad16,3).

From fmod.dll on, one thread of Spelunky 2 asks again and again for a 32 MB reservation hinted at a random address in the top TiB of an
8 TiB space; BCD's address map ends at 0x8000000000, so every request is refused (c0000018, up to 225 million times) and the main
thread never leaves its loop. With the key (0 = off, the default; 256..65536) NtAllocateVirtualMemory serves such a request without its
hint after N consecutive refusals on one thread of reservations of the same size hinted above the map's end.
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
SRC = (root / "build/ntdll-unix/virtual_ios.c").read_text()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


region = SRC[SRC.index("/* hint-storm-test:begin"):SRC.index("/* hint-storm-test:end */")]
HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
''' + region + r'''
int main( void )
{
    int fails = 0; unsigned i; struct ios_hint_storm hs = { 0, 0 };
#define T(c) do { if (!(c)) { printf( "FAIL line %d: %s\n", __LINE__, #c ); fails++; } } while (0)
    T( !ios_hint_storm_parse( NULL ) ); T( !ios_hint_storm_parse( "" ) ); T( !ios_hint_storm_parse( "0" ) );
    T( !ios_hint_storm_parse( "255" ) ); T( !ios_hint_storm_parse( "65537" ) ); T( !ios_hint_storm_parse( "12x" ) );
    T( ios_hint_storm_parse( "256" ) == 256 ); T( ios_hint_storm_parse( "4096" ) == 4096 ); T( ios_hint_storm_parse( "65536" ) == 65536 );
    for (i = 1; i < 4096; i++) T( !ios_hint_storm_note( &hs, 1, 0, 0x2000000, 4096 ) );   /* N-1 refusals: not served */
    T( ios_hint_storm_note( &hs, 1, 0, 0x2000000, 4096 ) );                                /* the N-th is served */
    T( ios_hint_storm_note( &hs, 1, 0, 0x2000000, 4096 ) );                                /* and the next ones (a served one does not reset) */
    T( !ios_hint_storm_note( &hs, 0, 0, 0, 4096 ) && hs.n >= 4096 );                         /* another failure: not counted, no reset */
    T( !ios_hint_storm_note( &hs, 1, 0, 0x2010000, 4096 ) && hs.n == 1 );                    /* a new size starts again */
    T( !ios_hint_storm_note( &hs, 0, 1, 0x1000, 4096 ) && hs.n == 0 );                       /* the thread's own success resets */
    puts( fails ? "FAILED" : "ok: off unless 256..65536; served from the N-th refusal on; a success resets" );
    return fails != 0;
}
'''
cc = shutil.which("cc") or shutil.which("clang")
if cc:
    with tempfile.TemporaryDirectory() as tmp:
        c = Path(tmp) / "t.c"
        c.write_text(HARNESS)
        exe = Path(tmp) / "t"
        r = subprocess.run([cc, "-O1", "-Wall", "-Werror", "-Wno-unused-function", "-o", str(exe), str(c)], capture_output=True, text=True)
        check("the parser and the counter compile on the host", r.returncode == 0, r.stderr[-2000:])
        if r.returncode == 0:
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            print("     " + run.stdout.strip().replace("\n", "\n     "))
            check("the parser and the counter behave as documented", run.returncode == 0, run.stdout)
else:
    print("note: no host C compiler; the counter was not run")

print("PASS: hinted reservation storm" if ok else "FAILED: hinted reservation storm")
sys.exit(0 if ok else 1)
