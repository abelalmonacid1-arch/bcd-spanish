#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[thread-sample] last-syscall: where a thread parked in a system call entered it (round 630, agent U S5).

Bendy and the Ink Machine (4A181J), Schedule I (NGN052), Slay the Spire 2 (62ZBCW): the sampler printed "NATIVE (no FEX state)" and an
empty stack scan for the game's main thread, parked in a wineserver wait; its own sp is on the kernel stack. The user state of the call
is in the thread's syscall frame.
"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
sig = (root / "build/ntdll-unix/signal_arm64_ios.c").read_text()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


head = "int ios_syscall_frame_user( uintptr_t teb, uint64_t *pc, uint64_t *lr, uint64_t *sp, unsigned *id )\n{\n"
fn = sig[sig.index(head):]
fn = fn[:fn.index("\n}\n") + 3]

frame_struct = sig[sig.index("struct syscall_frame\n{"):]
frame_struct = frame_struct[:frame_struct.index("};") + 2]
read64 = sig[sig.index("static int ios_exc_read64( uint64_t addr, uint64_t *out )"):]
read64 = read64[:read64.index("\n}\n") + 3]
harness = r'''
#include <stdint.h>
#include <stdio.h>
#include <stddef.h>
#include <string.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
typedef uint64_t ULONG64; typedef uint32_t ULONG; typedef struct { uint64_t lo, hi; } NEON128;
typedef struct { char pad[0x2f0]; unsigned char GdiTebBatch[0x4e8]; } TEB;
struct ntdll_thread_data { void *cpu_data[16]; void *jmp_buf; void *kernel_stack; void *syscall_frame; };
''' + frame_struct + "\n" + read64 + "\n" + fn + r'''
int main(void)
{
    static TEB teb;
    static struct syscall_frame frame;
    struct ntdll_thread_data *td = (struct ntdll_thread_data *)teb.GdiTebBatch;
    uint64_t pc = 0, lr = 0, sp = 0; unsigned id = 0; int r;
    frame.pc = 0x7ffe12345678ull; frame.lr = 0x7ffe12340000ull; frame.sp = 0x71fff00000ull; frame.syscall_id = 0x1e;
    td->syscall_frame = &frame;
    r = ios_syscall_frame_user((uintptr_t)&teb, &pc, &lr, &sp, &id);
    printf("%d %llx %llx %llx %x\n", r, (unsigned long long)pc, (unsigned long long)lr, (unsigned long long)sp, id);
    printf("%d", ios_syscall_frame_user(0, &pc, &lr, &sp, &id));
    td->syscall_frame = NULL;
    printf(" %d", ios_syscall_frame_user((uintptr_t)&teb, &pc, &lr, &sp, &id));
    td->syscall_frame = (void *)0x10;
    printf(" %d\n", ios_syscall_frame_user((uintptr_t)&teb, &pc, &lr, &sp, &id));
    return 0;
}
'''
cc = shutil.which("cc") or shutil.which("clang")
if sys.platform != "darwin" or not cc:
    print("skip the compiled part: macOS and a C compiler are needed")
else:
    with tempfile.TemporaryDirectory(prefix="madeira-ts-syscall-") as d:
        d = Path(d)
        (d / "t.c").write_text(harness)
        b = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", str(d / "t.c"), "-o", str(d / "t")],
                           capture_output=True, text=True)
        check("the helper builds on the host with the real syscall frame", b.returncode == 0, b.stderr[-1200:])
        if b.returncode == 0:
            out = subprocess.run([str(d / "t")], capture_output=True, text=True).stdout.split("\n")
            check("a frame's pc, lr, sp and call number come back", out[0] == "1 7ffe12345678 7ffe12340000 71fff00000 1e", out)
            check("no TEB, a NULL frame and an unreadable frame give 0", out[1] == "0 0 0", out)

print("PASS: [thread-sample] last-syscall" if ok else "FAILED: [thread-sample] last-syscall")
sys.exit(0 if ok else 1)
