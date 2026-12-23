#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[stack-narrow] (round 714, agent M4 D7; Gal*Gun: Double Peace RZM5YP): the failure-path line that names a program's access to
the low 32 bits of its own stack. Log only.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
hdr = (R / "build/ntdll-unix/ios_stack_narrow_diag.h").read_text()
CC = os.environ.get("CC") or shutil.which("cc") or "clang"
failures = 0


def require(cond, label):
    global failures
    print(("PASS: " if cond else "FAIL: ") + label)
    if not cond:
        failures += 1


fn = re.search(r"static uint64_t ios_stack_narrow_real\(.*?\n}\n", hdr, re.S)
require(fn is not None, "ios_stack_narrow_real is in ios_stack_narrow_diag.h")

main = r'''
#include <stdint.h>
#include <stdio.h>
FN
static int failed;
static void check(int ok, const char *label) { printf("%s%s\n", ok ? "PASS: " : "FAIL: ", label); if (!ok) failed++; }
int main(void) {
    const uint64_t d = 0x703b7b0000ull, b = 0x703bfb0000ull;
    check(ios_stack_narrow_real(0x3bfaf290ull, 1, d, b) == 0x703bfaf290ull, "RZM5YP: 0x3bfaf290 -> 0x703bfaf290");
    check(ios_stack_narrow_real(0x3bfaf290ull, 8, d, b) == 0x703bfaf290ull, "  an 8-byte store there too");
    check(ios_stack_narrow_real(0x3b7b0000ull, 1, d, b) == d, "the first byte of the reservation");
    check(ios_stack_narrow_real(0x3bfaffffull, 1, d, b) == b - 1, "the last byte");
    check(ios_stack_narrow_real(0x3bfafff8ull, 16, d, b) == 0, "a span that runs off the end: 0");
    check(ios_stack_narrow_real(0x3b7affffull, 1, d, b) == 0, "one byte below the range: 0");
    check(ios_stack_narrow_real(0x7b3bfaf290ull, 1, d, b) == 0, "an address above 4 GB: 0");
    check(ios_stack_narrow_real(0x3bfaf290ull, 0, d, b) == 0, "an empty access: 0");
    check(ios_stack_narrow_real(0x10000ull, 1, 0x8000ull, 0x810000ull) == 0, "a stack already below 4 GB: 0");
    check(ios_stack_narrow_real(0xfff80000ull, 1, 0x70fff00000ull, 0x7100100000ull) == 0, "a reservation crossing a 4 GB line: 0");
    check(ios_stack_narrow_real(0x3bfaf290ull, 1, b, b) == 0, "an empty reservation: 0");
    return failed ? 1 : 0;
}
'''
if fn:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "t.c"
        src.write_text(main.replace("FN", fn.group(0)))
        out = Path(tmp) / "t"
        build = subprocess.run([CC, "-O1", "-Wall", "-Werror", "-Wno-unused-function", str(src), "-o", str(out)], capture_output=True, text=True)
        if build.returncode != 0:
            print(build.stderr[-2000:])
            require(False, "the production ios_stack_narrow_real compiles on the host")
        else:
            run = subprocess.run([str(out)], capture_output=True, text=True)
            print(run.stdout, end="")
            if run.returncode != 0:
                failures += 1
print("\n%s" % ("ALL PASS" if failures == 0 else "%d FAILURE(S)" % failures))
sys.exit(0 if failures == 0 else 1)
