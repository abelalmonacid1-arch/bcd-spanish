#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Round 626 (agent P S8; E9C6ME and 14 archive logs): ios_exc_read64 (mach_vm_read_overwrite), the read helper of the Mach exception
thread, answers for a wild register (x16 = 0xffffffffffff) and never faults: a fault inside the thread that serves every Mach exception
hangs the app. The helper is compiled and run on this Mac against mapped and unmapped addresses."""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok = ok and bool(cond)


src = (R / "build/ntdll-unix/signal_arm64_ios.c").read_text()
m = re.search(r"static int ios_exc_read64\( uint64_t addr, uint64_t \*out \)\n\{\n(.*?)\n\}\n", src, re.S)
if not m:
    print("FAIL ios_exc_read64 is not found in build/ntdll-unix/signal_arm64_ios.c")
    sys.exit(1)

cc = shutil.which("clang") or shutil.which("cc")
if not cc or sys.platform != "darwin":
    print("note: no macOS host compiler; the runtime part is skipped")
else:
    prog = "#include <mach/mach.h>\n#include <mach/mach_vm.h>\n#include <stdint.h>\n#include <stdio.h>\n" + m.group(0) + r'''
static uint64_t mapped = 0x1122334455667788ULL;
int main(void)
{
    uint64_t v = 0;
    int a = ios_exc_read64( (uint64_t)(uintptr_t)&mapped, &v );
    int b = ios_exc_read64( 0x1000000004dfULL, &v );          /* E9C6ME's address: not mapped */
    int c = ios_exc_read64( 0xffffffffffffULL + 0x4e0, &v );   /* the wild x16 itself */
    printf("%d %d %d %d\n", a, a ? (v == 0x1122334455667788ULL) : 0, b, c);
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as d:
        c = Path(d) / "t.c"; c.write_text(prog); exe = Path(d) / "t"
        r = subprocess.run([cc, "-O1", "-o", str(exe), str(c)], capture_output=True, text=True)
        check("the helper compiles on the host", r.returncode == 0)
        if r.returncode == 0:
            out = subprocess.run([str(exe)], capture_output=True, text=True)
            check("a mapped address reads its value; the two unmapped ones answer 0, with no signal",
                  out.returncode == 0 and out.stdout.split() == ["1", "1", "0", "0"])
print("PASS: ios_exc_read64" if ok else "FAILED")
sys.exit(0 if ok else 1)
