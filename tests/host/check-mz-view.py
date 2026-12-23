#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""An executable request outside the Wine view of its nearest MZ page is not that image's tail (round 624).

R.E.P.O. (Send Logs AJ7RNE, 1JXGHN, X8X6QM, YRCHHS on build 623, 1CQBCV on 622) and other Unity games on Mono: Mono maps its
assemblies as plain files, so the view ends where the file ends while the PE header's SizeOfImage reaches further; Mono's next
64 KB RWX code chunk started in that slack and mprotect_exec took its first 16 KB page for the image's tail (no store alias,
"[store-noalias] #1 ... NO pool/anon alias", then FEX's CodeInvalidationMutex leaked and the game never drew a frame).
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:2000])


header = root / "build/ntdll-unix/ios_mz_view.h"
src = root / "build/ntdll-unix/virtual_ios.c"
text = src.read_text(errors="replace")

# ---------------------------------------------------------------- the header, compiled on the host
harness = r'''
#include <stdio.h>
#include <stdint.h>
#include "ios_mz_view.h"
static int fails;
#define EXPECT(c, what) do { if (!(c)) { printf("FAIL %s\n", what); fails++; } } while (0)
int main(void)
{
    /* AJ7RNE (623): assembly view 0x7059480000+0x20000, SizeOfImage 0x24000, Mono chunk at 0x70594a0000 */
    EXPECT(!ios_mz_view_reaches(0x7059480000ULL, 0x20000, 0x70594a0000ULL), "AJ7RNE: the chunk behind the file view");
    /* 1CQBCV (622): view 0x71b0f70000+0x110000, chunk at 0x71b1080000 */
    EXPECT(!ios_mz_view_reaches(0x71b0f70000ULL, 0x110000, 0x71b1080000ULL), "1CQBCV: the chunk behind the file view");
    /* a genuine image: a SEC_IMAGE view spans SizeOfImage */
    EXPECT(ios_mz_view_reaches(0x71f28c0000ULL, 0x2433000, 0x71f28c0000ULL), "image: its base");
    EXPECT(ios_mz_view_reaches(0x71f28c0000ULL, 0x2433000, 0x71f28c0000ULL + 0x2400000), "image: its last section");
    EXPECT(ios_mz_view_reaches(0x71f28c0000ULL, 0x2433000, 0x71f28c0000ULL + 0x2433000 - 0x3000), "image: 12 KB before the end");
    EXPECT(!ios_mz_view_reaches(0x71f28c0000ULL, 0x2433000, 0x71f28c0000ULL + 0x2433000), "the view's end is outside");
    EXPECT(!ios_mz_view_reaches(0x71f28c0000ULL, 0x2433000, 0x71f28c0000ULL - 0x4000), "below the view is outside");
    EXPECT(!ios_mz_view_reaches(0xfffffffffff00000ULL, 0x200000, 0x10000ULL), "no wrap-around at the top of the address space");
    /* 5KTS89 (724): its header is inside the reused view, but the full copy is not. */
    EXPECT(ios_mz_view_reaches(0x71b8660000ULL, 0x10000, 0x71b8660000ULL), "5KTS89: the header fits");
    EXPECT(!ios_mz_view_contains_range(0x71b8660000ULL, 0x10000, 0x71b8660000ULL, 0x5c0000), "5KTS89: the copy crosses the view");
    EXPECT(ios_mz_view_contains_range(0x71b8660000ULL, 0x5c0000, 0x71b8660000ULL, 0x5c0000), "a complete image fits");
    EXPECT(ios_mz_view_contains_range(0x71b8660000ULL, 0x5c0000, 0x71b8670000ULL, 0x5b0000), "a complete subrange fits");
    EXPECT(!ios_mz_view_contains_range(0x71b8660000ULL, 0x5c0000, 0x71b8670000ULL, 0x5b0001), "one byte outside does not fit");
    EXPECT(!ios_mz_view_contains_range(UINTPTR_MAX - 10, 20, UINTPTR_MAX - 5, 7), "a wrapped image does not fit");
    if (!fails) printf("header-ok\n");
    return fails != 0;
}
'''
cc = shutil.which("cc") or shutil.which("clang")
if cc and header.exists():
    with tempfile.TemporaryDirectory() as tmp:
        c = Path(tmp) / "t.c"
        c.write_text(harness)
        exe = Path(tmp) / "t"
        b = subprocess.run([cc, "-Wall", "-Werror", "-I", str(header.parent), "-o", str(exe), str(c)], capture_output=True, text=True)
        check("the header compiles on the host (-Wall -Werror)", b.returncode == 0, b.stderr)
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            check("view geometry: AJ7RNE and 1CQBCV chunks are outside, a genuine image's pages are inside", r.returncode == 0 and "header-ok" in r.stdout, r.stdout)
else:
    print("skip the host compile: no C compiler")

# Exercise the actual map query with readable adjacent regions, a PROT_NONE page and a hole.
if cc and sys.platform == "darwin":
    start = text.index("static BOOL ios_mz_source_readable(")
    check_span = text[start:text.index("\n}\n", start) + 3]
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "span"
        program = r'''
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <sys/mman.h>
#include <unistd.h>
#include "ios_mz_view.h"
typedef int BOOL;
@CHECK_SPAN@
int main(void)
{
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    char *p = mmap(NULL, 3 * page, PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0);
    if (p == MAP_FAILED || mprotect(p + page, page, PROT_NONE)) return 1;
    if (!ios_mz_source_readable((uintptr_t)p, page)) return 2;
    if (ios_mz_source_readable((uintptr_t)p, 3 * page)) return 3;
    if (mprotect(p + page, page, PROT_READ)) return 4;
    if (!ios_mz_source_readable((uintptr_t)p, 3 * page)) return 5;
    if (munmap(p + page, page)) return 6;
    if (ios_mz_source_readable((uintptr_t)p, 3 * page)) return 7;
    if (ios_mz_source_readable(UINTPTR_MAX - 3, 8) || ios_mz_source_readable((uintptr_t)p, 0)) return 8;
    return munmap(p, page) || munmap(p + 2 * page, page);
}
'''.replace("@CHECK_SPAN@", check_span)
        b = subprocess.run([cc, "-Wall", "-Werror", "-I", str(header.parent), "-x", "c", "-o", str(exe), "-"],
                           input=program, capture_output=True, text=True)
        check("the Mach readable-span check compiles on macOS", b.returncode == 0, b.stderr)
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            check("complete split Mach views pass, PROT_NONE and gaps fail without reading them", r.returncode == 0, r.returncode)

print("PASS: mz view check" if ok else "FAILED: mz view check")
sys.exit(0 if ok else 1)
