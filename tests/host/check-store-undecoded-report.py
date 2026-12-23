#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Night round 2026-11-11 (agent G9 S11; tModLoader 40CM32 and 7GA4A9, 173 archive logs).

S11: the Mach exception thread's "[store-undecoded] ... ADD THIS ENCODING to the case-4 emulator" line was printed for faults that are not
stores: an instruction FETCH from a page that is not executable (pc equals the address: `brk` 0xd4200000, `sub sp,sp,#0x40` 0xd10103ff, `mrs`
0xd53bd079, `str x30,[sp,#-16]!` 0xf81f0ffe fetched as code) and any word outside the A64 load/store group. The line is capped at 8 prints,
so those prints also took the place of the genuine gaps. Now such a fault gets its own, shorter line with its own cap (3) and the same
"[store-undecoded]" tag (auto-tune's rules read the tag: fex-avx-on excludes a log that has one); a genuine gap keeps the old line and cap.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    if not cond and detail:
        print(detail)
    ok = ok and bool(cond)


src = (R / "build/ntdll-unix/signal_arm64_ios.c").read_text()

# 1. the nostore expression, extracted from the source ------------------------------------------------------------------------------------
u0 = src.find("static int undecoded_n;\n                        static int undecoded_nostore_n;")
u1 = src.find("if (emulated)", u0)
rep = src[u0:u1]
m = re.search(r"const int nostore = (.*?);\n\s*if \(nostore\)", rep, re.S)
expr = re.sub(r"\s+\)", ")", re.sub(r"\s+", " ", re.sub(r"/\*.*?\*/", "", m.group(1)))).strip() if m else ""
check("the nostore expression is found in the report block", u0 >= 0 and u1 > u0 and expr)

# 2. the real expression, compiled ----------------------------------------------------------------------------------------------------------
cc = shutil.which("clang") or shutil.which("cc")
if not cc:
    print("note: no C compiler; the compiled part is skipped")
elif expr:
    prog = ("#include <stdint.h>\n#include <stdio.h>\nstatic int f( uint64_t fault_pc, uint64_t fault_addr, uint32_t insn )\n{\n    const int nostore = %s;\n"
            "    return nostore;\n}\nint main( void )\n{\n" % expr)
    cases = [
        ("brk #0x1000 at a fetch", 0x1000, 0x1000, 0xd4200000, 1),
        ("sub sp,sp,#0x40 at a fetch", 0x2000, 0x2000, 0xd10103ff, 1),
        ("mrs at a fetch", 0x3000, 0x3000, 0xd53bd079, 1),
        ("str x30,[sp,#-16]! fetched as code (7GA4A9)", 0x4000, 0x4000, 0xf81f0ffe, 1),
        ("str x19,[sp,#-16]! fetched as code (7GA4A9)", 0x5000, 0x5000, 0xf81f0ff3, 1),
        ("a data-processing word with pc != addr", 0x6000, 0x7000, 0xd10103ff, 1),
        ("strh w10,[x12,#56]! (pre-index) data store", 0x151b0beb4, 0x7257890038, 0x78038d8a, 0),
        ("casal x8,x0,[x19] (Jetboard Joust, N4F8JR)", 0x8000, 0x9000, 0xc8e8ff60, 0),
        ("stlxrb w12,w11,[x8] (Graveyard Keeper 2)", 0x8000, 0x9000, 0x880cfd0b, 0),
        ("ldadd w6,w1,[x8] (the 0xb8f60106 line)", 0x8000, 0x9000, 0xb8f60106, 0),
        ("stp q16,q17,[x11],#32 (ULTRAKILL)", 0x8000, 0x9000, 0xac814570, 0),
        ("str x1,[x2] (unsigned offset)", 0x8000, 0x9000, 0xf9000041, 0),
        ("dc zva, x5 (a system instruction that writes)", 0x8000, 0x9000, 0xd50b7425, 0),
        ("dc civac, x5 (a cache op, not a write)", 0x8000, 0x9000, 0xd50b7e25, 1),
    ]
    for i, c in enumerate(cases):
        prog += '    printf( "%%d\\n", f( 0x%xull, 0x%xull, 0x%08xu ) );\n' % (c[1], c[2], c[3])
    prog += "    return 0;\n}\n"
    with tempfile.TemporaryDirectory() as d:
        cf = Path(d) / "t.c"
        cf.write_text(prog)
        exe = Path(d) / "t"
        r = subprocess.run([cc, "-O1", "-o", str(exe), str(cf)], capture_output=True, text=True)
        check("the extracted expression compiles", r.returncode == 0, r.stderr[-2000:])
        if r.returncode == 0:
            out = subprocess.run([str(exe)], capture_output=True, text=True).stdout.split()
            for i, c in enumerate(cases):
                check("%s -> %s" % (c[0], "nostore (short line)" if c[4] else "genuine (ADD THIS ENCODING)"), out[i] == str(c[4]))

print("PASS: the [store-undecoded] report names only real store gaps" if ok else "FAILED")
sys.exit(0 if ok else 1)
