#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[dir-slow] / [dir-storm] name where a process spends its time listing directories (night round 2026-11-11, A2 S4;
Spec Ops: The Line 0TF6NN, 82Y3VH: the Steam Client Service's thread sits at 95 % CPU in NtQueryDirectoryFile and no log says which directory).
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
MARKER = "madeira-bcd: [dir-storm]"
FILE = "dlls/ntdll/unix/file.c"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wine = None
for cand in (root / "wine", Path(os.environ.get("WINE_SRC", "/nonexistent")), Path.home() / "madeira-bcd/wine"):
    if (cand / FILE).is_file():
        wine = cand
        break
if not wine:
    print("FAIL: directory storm census: no wine source (check out the submodule or set WINE_SRC)")
    sys.exit(1)

patched = (wine / FILE).read_text()
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    cc = shutil.which("cc")
    helper = patched[patched.index("#ifdef WINE_IOS\n/* " + MARKER):]
    helper = helper[:helper.index("#endif\n\n") + len("#endif\n")]
    harness = r'''
#define WINE_IOS 1
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <limits.h>
#include <unistd.h>
#include <mach/mach_time.h>
typedef unsigned short WCHAR;
typedef unsigned int ULONG;
typedef struct { unsigned short Length, MaximumLength; WCHAR *Buffer; } UNICODE_STRING;
typedef struct { unsigned int Status; unsigned long Information; } IO_STATUS_BLOCK;
struct dir_data { unsigned int count, pos; };
static unsigned long long fake_now;
#define mach_absolute_time() fake_now
@HELPER@
static unsigned long long ticks(unsigned long long ms)
{
    mach_timebase_info_data_t tb;
    mach_timebase_info(&tb);
    return ms * 1000000ull * tb.denom / tb.numer;
}
int main(int argc, char **argv)
{
    int mode = atoi(argv[1]), i, fd = open(argv[2], O_RDONLY);
    IO_STATUS_BLOCK io = { 0, 8160 };
    struct dir_data data = { 31422, 1180 };
    WCHAR star = '*';
    UNICODE_STRING mask = { 2, 2, &star };
    unsigned long long t0;
    if (mode == 9) { printf("%d\n", madeira_ds_on()); return 0; }
    fake_now = ticks(1000);
    madeira_ds_note(fake_now, fd, 0, &io, &data, &mask);          /* the first call (no time passes) opens the window at t=1 s */
    switch (mode)
    {
    case 0: /* storm: ten calls of 300 ms, 7 s of quiet, then a 1 ms call that crosses the ten seconds */
        for (i = 0; i < 10; i++) { t0 = fake_now; fake_now += ticks(300); madeira_ds_note(t0, fd, 0, &io, &data, &mask); }
        fake_now += ticks(7000);
        t0 = fake_now; fake_now += ticks(1); madeira_ds_note(t0, fd, 0, &io, &data, &mask);
        break;
    case 1: /* one slow listing */
        t0 = fake_now; fake_now += ticks(812); madeira_ds_note(t0, fd, 0, &io, &data, &mask);
        break;
    case 2: /* quiet window: 100 calls of 5 ms, a window end */
        for (i = 0; i < 100; i++) { t0 = fake_now; fake_now += ticks(5); madeira_ds_note(t0, fd, 0, &io, &data, &mask); }
        fake_now += ticks(10000); t0 = fake_now; fake_now += ticks(1); madeira_ds_note(t0, fd, 0, &io, &data, &mask);
        break;
    case 3: /* 30 storm windows, 20 slow listings */
        for (i = 0; i < 30; i++)
        {
            t0 = fake_now; fake_now += ticks(3000); madeira_ds_note(t0, fd, 0, &io, &data, &mask);
            fake_now += ticks(10000); t0 = fake_now; fake_now += ticks(1); madeira_ds_note(t0, fd, 0, &io, &data, &mask);
        }
        for (i = 0; i < 20; i++) { t0 = fake_now; fake_now += ticks(600); madeira_ds_note(t0, fd, 0, &io, &data, &mask); }
        break;
    }
    return 0;
}
'''
    (t / "h.c").write_text(harness.replace("@HELPER@", helper))
    b = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wno-unused-function", "-o", str(t / "h"), str(t / "h.c")], capture_output=True, text=True)
    check("the helper compiles on the host", b.returncode == 0, b.stderr[-1500:])
    if b.returncode == 0:
        d = t / "dosdevices" / "c:" / "windows" / "system32"
        d.mkdir(parents=True)

        def run(mode, env=None):
            e = dict(os.environ)
            e.pop("MADEIRA_DIR_STORM", None)
            e.update(env or {})
            p = subprocess.run([str(t / "h"), str(mode), str(d)], capture_output=True, text=True, env=e)
            return p.stdout.strip(), p.stderr.splitlines()
        o, l = run(0)
        storm = [x for x in l if x.startswith("[dir-storm]")]
        check("a window with ten 300 ms listings: one [dir-storm] line with the calls, the time, the bytes, the slowest call, the size and the path",
              len(storm) == 1 and not [x for x in l if x.startswith("[dir-slow]")]
              and re.fullmatch(r"\[dir-storm\] r652 10s: calls=12 ms-in-calls=300\d \(30% of the window\) bytes=97920 slowest=300 ms names=31422 "
                               r"dir=c:/windows/system32", storm[0]) is not None, l)
        o, l = run(1)
        check("one 812 ms listing: one [dir-slow] line with the status, bytes, names, position, mask and path",
              l == ["[dir-slow] r652 812 ms status=0x00000000 bytes=8160 names=31422 pos=1180 mask=* dir=c:/windows/system32"], l)
        o, l = run(2)
        check("a quiet window (100 calls of 5 ms) prints nothing", l == [], l)
        o, l = run(3)
        check("24 [dir-storm] lines and 12 [dir-slow] lines at most",
              len([x for x in l if x.startswith("[dir-storm]")]) == 24 and len([x for x in l if x.startswith("[dir-slow]")]) == 12, len(l))
        o, _ = run(9)
        o0, _ = run(9, {"MADEIRA_DIR_STORM": "0"})
        o1, _ = run(9, {"MADEIRA_DIR_STORM": "1"})
        check("MADEIRA_DIR_STORM=0 switches it off, unset and 1 leave it on", (o, o0, o1) == ("1", "0", "1"), (o, o0, o1))

print("PASS: directory storm census" if ok else "FAIL: directory storm census")
sys.exit(0 if ok else 1)
