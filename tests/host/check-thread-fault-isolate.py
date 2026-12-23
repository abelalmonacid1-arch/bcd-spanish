#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_THREAD_FAULT_ISOLATE: a listed DLL's own thread that dies unhandled ends only itself (round 630, agent G3 S4).

TEKKEN 7 (37CPHE, FQEKA1, 1TQHPW, HFT0B5): NVIDIA's GfeSDK.dll starts a worker thread in NVGSDK_Create; Create fails without GeForce
Experience, the object is freed, and the leftover thread enters the freed critical section about 2 s later: the unhandled c0000008 ended
the game, which played at 57 FPS.
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
thread = (root / "build/ntdll-unix/thread_ios.c").read_text()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1800]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


block = thread[thread.index("/* thread-isolate-test:begin"):thread.index("/* thread-isolate-test:end */")]
harness = r'''
#include <stdio.h>
#include <string.h>
#include <stdint.h>
''' + block + r'''
int main( void )
{
    static const char *values[] = { "GfeSDK.dll", "GfeSDK.dll,nvapi64.DLL", "a.dll,b.dll,c.dll,d.dll", "a.dll,b.dll,c.dll,d.dll,e.dll",
                                     "", "GfeSDK", ".dll", "Gfe SDK.dll", "GfeSDK.dll,", ",GfeSDK.dll", "x.exe",
                                     "@A60@.dll", "@A61@.dll" };
    char list[4][65];
    unsigned int i;
    for (i = 0; i < sizeof(values) / sizeof(values[0]); i++) printf( "%d ", ios_thr_isolate_parse( values[i], list, 4 ) );
    printf( "%d\n", ios_thr_isolate_parse( NULL, list, 4 ) );
    ios_thr_isolate_parse( "GfeSDK.dll,nvapi64.DLL", list, 4 );
    printf( "%d %d %d %d %d %d\n", ios_thr_isolate_match( "GfeSDK.dll", list, 2 ), ios_thr_isolate_match( "gfesdk.DLL", list, 2 ),
            ios_thr_isolate_match( "NVAPI64.dll", list, 2 ), ios_thr_isolate_match( "GfeSDK2.dll", list, 2 ),
            ios_thr_isolate_match( "", list, 2 ), ios_thr_isolate_match( NULL, list, 2 ) );
    return 0;
}
'''
harness = harness.replace("@A60@", "a" * 60).replace("@A61@", "a" * 61)   # names of 64 and 65 characters
cc = shutil.which("cc") or shutil.which("clang")
if not cc:
    print("skip the compiled part: no C compiler")
else:
    with tempfile.TemporaryDirectory(prefix="madeira-thr-isolate-") as d:
        d = Path(d)
        (d / "t.c").write_text(harness)
        b = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-unused-variable", str(d / "t.c"),
                            "-o", str(d / "t")], capture_output=True, text=True)
        check("the parser and the match build on the host (warnings are errors)", b.returncode == 0, b.stderr[-1500:])
        if b.returncode == 0:
            out = subprocess.run([str(d / "t")], capture_output=True, text=True).stdout.splitlines()
            check("1-4 names ending .dll count; 5 names, a bad name, an empty name, a name over 64 characters or none turn the key off",
                  out[0] == "1 2 4 0 0 0 0 0 0 0 0 1 0 0", out)
            check("the match is by file name, any case, exact", out[1] == "1 1 1 0 0 0", out)

print("PASS: thread fault isolation (MADEIRA_THREAD_FAULT_ISOLATE)" if ok else "FAILED: thread fault isolation")
sys.exit(0 if ok else 1)
