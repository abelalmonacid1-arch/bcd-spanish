#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_EXE_WINDOW_HANDOFF: the claim on the fixed-base window becomes OWNED for an image of any size (virtual_ios.c).

A claim on the window is noted with the host-page-rounded size, while the image view commits with SizeOfImage. With the
switch on, ios_exe_win_commit_claim rounds the size too, so an image whose size is not a multiple of 16 KB becomes OWNED
and the window can be handed on to a relaunched copy of the same program. Without the switch, or with 0, such an image
stays CLAIMING.

The window code is cut out of virtual_ios.c, compiled and run on the host with the switch unset, 0 and 1.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
src = (root / "build/ntdll-unix/virtual_ios.c").read_text()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("  " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


start = src.index("static uint64_t ios_exe_win_base, ios_exe_win_size;")
commit = src.index("void ios_exe_win_commit_claim( void *base, size_t size, int mapped )\n{")
chunk = src[start:src.index("\n}\n", commit) + 3]

harness = r'''
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <stdarg.h>
#include <fcntl.h>
#include <unistd.h>
#include <pthread.h>
#include <sys/mman.h>
typedef int kern_return_t;
typedef uintptr_t vm_address_t;
typedef size_t vm_size_t;
#define KERN_SUCCESS 0
#define ROUND_SIZE(addr, size, mask) ((((size_t)(size)) + ((uintptr_t)(addr) & (mask)) + (mask)) & ~(size_t)(mask))
static const uintptr_t host_page_mask = 0x3fff;
static unsigned mach_task_self(void) { return 1; }
static kern_return_t vm_deallocate(unsigned task, vm_address_t a, vm_size_t s) { (void)task; (void)a; (void)s; return KERN_SUCCESS; }
static void ios_va_release_note(void) {}
static char out[1 << 16]; static size_t outn;
static int fake_dprintf(int fd, const char *f, ...)
{ va_list ap; int w; (void)fd; va_start(ap, f); w = vsnprintf(out + outn, sizeof out - outn, f, ap); va_end(ap); if (w > 0) outn += w; return w; }
#define dprintf fake_dprintf
''' + chunk + r'''
#undef dprintf
static void *anon_mmap_tryfixed(void *start, size_t size, int prot, int flags) { (void)size; (void)prot; (void)flags; return start; }
#define WIN ((const void *)0x140000000ull)
static int fail(const char *what) { printf("%s\nFAIL: %s\n", out, what); return 1; }

int main(int argc, char **argv)
{
    const char *s = argc > 1 ? argv[1] : "";
    setenv("WINE_IOS_EXE_WINDOW", "140000000:8000000", 1);
    /* an image of 0x7526000 bytes: the claim is noted with the host-page-rounded 0x7528000 (map_fixed_area), the image
     * view commits with SizeOfImage */
    if (ios_exe_win_claim(WIN, 0x7528000) != 1) return fail("the claim did not get the window");
    ios_exe_win_commit_claim((void *)WIN, 0x7526000, 1);
    if (!strcmp(s, "off") || !strcmp(s, "zero"))
    {
        if (ios_exewin_st != IOS_EXEWIN_CLAIMING) return fail("without the switch an unaligned image no longer stays CLAIMING (the old behaviour)");
        printf("PASS: switch %s: an image whose size is not a multiple of 16 KB stays CLAIMING, as before\n", s);
        return 0;
    }
    if (!strcmp(s, "on"))
    {
        if (ios_exewin_st != IOS_EXEWIN_OWNED) return fail("with the switch the unaligned image did not become OWNED");
        printf("PASS: switch on: the same image becomes OWNED\n");
        return 0;
    }
    return 2;
}
'''

cc = os.environ.get("CC", "cc")
with tempfile.TemporaryDirectory(prefix="madeira-exe-handoff-") as directory:
    c = Path(directory) / "h.c"
    exe = Path(directory) / "h"
    c.write_text(harness)
    b = subprocess.run([cc, "-std=gnu11", "-Wall", "-Werror", "-Wno-unused-function", "-Wno-unused-variable", "-Wno-misleading-indentation",
                        "-fsanitize=address,undefined", "-o", str(exe), str(c), "-lpthread"], capture_output=True, text=True)
    check("the window code builds on the host", b.returncode == 0, b.stdout + b.stderr)
    if b.returncode == 0:
        for scenario, value in (("off", None), ("zero", "0"), ("on", "1")):
            env = {k: v for k, v in os.environ.items() if k not in ("MADEIRA_EXE_WINDOW_HANDOFF", "MADEIRA_FIXED_BASE_GUARD")}
            if value is not None:
                env["MADEIRA_EXE_WINDOW_HANDOFF"] = value
            r = subprocess.run([str(exe), scenario], capture_output=True, text=True, env=env)
            check("MADEIRA_EXE_WINDOW_HANDOFF=%r" % value, r.returncode == 0 and "PASS" in r.stdout, r.stdout + r.stderr)

print("PASS: exe window handoff" if ok else "FAIL: exe window handoff")
sys.exit(0 if ok else 1)
