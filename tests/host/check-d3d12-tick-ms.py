#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Direct3D 12 layer's own millisecond count (build 657; madeira-d3d12/src/pe/madeira_d3d12.c, mad_tick_ms).

kernel32's GetTickCount is three instructions that read the shared data page at its Windows address
(mov w8, #0x7ffe0320; ldr w0, [x8]). iOS maps nothing below 4 GB, so in BCD every call is an exception that Wine's exception
thread serves: "[subfloor] ml956 serviced N access(es) ... latest guest 0x7ffe0320 ... insn=0xb9400100". The layer's
indirect-argument probe called GetTickCount for every indirect draw and dispatch it replayed, before it looked at its own
switch (so ind-probe = 0 did not help), and pipeline creation called it once per pipeline.
The Last of Us Part I (the owner's log of 2026-11-12 19:48, build 656): 983,041 such exceptions in 222 s; 6,000 to 15,000 a
second in play, where the game replays 4,500 to 16,800 ExecuteIndirect calls a second; the exception thread at 16-28 % of a
core, and the thread inside ExecuteCommandLists stopped for each one. An earlier log of the same build (13:00) has the
handler's own count by caller: 913,610 of 1,048,576 inside ExecuteCommandLists, 86,039 and 28,350 at pipeline creation.
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:1500])


SRC = (R / "madeira-d3d12/src/pe/madeira_d3d12.c").read_text()

# --- the source ---------------------------------------------------------------
tick = SRC[SRC.index("static inline UINT64 mad_tick(void) {"):SRC.index("/* madeira-bcd ENCODE-BATCH (bcd.cfg encode-batch, default 1;")]


# --- on the host ---------------------------------------------------------------
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if cc:
    prog = r'''
#include <stdio.h>
#include <stdint.h>
#include <time.h>
#include <unistd.h>
typedef uint64_t UINT64; typedef int64_t LONG64; typedef uint32_t DWORD;
typedef union { LONG64 QuadPart; } LARGE_INTEGER;
static void QueryPerformanceCounter(LARGE_INTEGER *t) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); t->QuadPart = (LONG64)ts.tv_sec * 1000000000ll + ts.tv_nsec; }
static void QueryPerformanceFrequency(LARGE_INTEGER *f) { f->QuadPart = 1000000000ll; }
static LONG64 mad_qpc(void) { LARGE_INTEGER t; QueryPerformanceCounter(&t); return t.QuadPart; }
static UINT64 g_es_freq;
''' + tick + r'''
int main(void) {
    DWORD a, b, c; int i, back = 0;
    a = mad_tick_ms();
    for (i = 0; i < 200000; i++) { c = mad_tick_ms(); if ((DWORD)(c - a) > 0x80000000u) back++; }
    usleep(120000);
    b = mad_tick_ms();
    printf("%u %d %llu\n", (unsigned)(b - a), back, (unsigned long long)mad_tick_freq());
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "t.c"
        src.write_text(prog)
        exe = pathlib.Path(td) / "t"
        r = subprocess.run([cc, "-O1", "-Wall", "-Wno-unused-function", "-o", str(exe), str(src)], capture_output=True, text=True)
        check("the count compiles on the host from the source", r.returncode == 0, r.stderr[-1500:])
        if r.returncode == 0:
            out = subprocess.run([str(exe)], capture_output=True, text=True).stdout.split()
            check("120 ms of sleep reads as 100-400 ms; the count never goes back in 200,000 reads; the frequency is not zero",
                  len(out) == 3 and 100 <= int(out[0]) <= 400 and out[1] == "0" and int(out[2]) > 0, out)
else:
    print("note: no host C compiler; the count was not run")


print("PASS: d3d12-tick-ms" if ok else "FAILED: d3d12-tick-ms")
sys.exit(0 if ok else 1)
