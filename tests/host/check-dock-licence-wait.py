#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Dock's licence wait: a late Steam sign-in still gets time for the licence list (round 630, agent U S3).

444TS8: the sign-in took 64 s of the Dock's 90 s, the licence list had 26 s and the start ended with code 34.
"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


dock = next((d for d in (root / "madeira-dock", Path.home() / "madeira-bcd/madeira-dock") if (d / "src/session.c").is_file()), None)
if dock is None:
    print("skip: the Dock source is not at hand (madeira-dock submodule)")
else:
    with tempfile.TemporaryDirectory(prefix="madeira-dock-licence-") as td:
        t = Path(td)
        once = (dock / "src/session.c").read_text()
        loop = once[once.index("    uint64_t deadline = begin + 90000;\n"):]
        loop = loop[:loop.index("\n    if (blips) o->event(")]
        moved = loop[loop.index("if (!deadline_moved) {"):]
        moved = moved[:moved.index("\n                }\n") + 18]

        # the deadline's arithmetic, cut from session.c
        init = once[once.index("    const char *licence_wait = getenv(\"MADEIRA_DOCK_LICENCE_WAIT\");\n"):once.index("    for (unsigned tick = 0; tick < 9000")]
        branch = moved
        harness = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
struct obs { void (*event)(const char *, int32_t); };
static int32_t last_event = -1;
static void ev(const char *name, int32_t v) { if (!strcmp(name, "session-licence-wait-ms")) last_event = v; }
static uint64_t deadline_after(uint64_t begin, int64_t first, int64_t second)
{
    struct obs obs = { ev }, *o = &obs;
''' + init + r'''
    uint64_t times[2] = { (uint64_t)first, (uint64_t)second };
    for (int i = 0; i < 2; i++) {
        if (times[i] == (uint64_t)-1) continue;
        uint64_t now = begin + times[i];
        ''' + branch.replace("\n", "\n    ") + r'''
    }
    return deadline - begin;
}
int main(void)
{
    printf("%llu %llu %llu %llu %llu", (unsigned long long)deadline_after(1000, 1000, -1), (unsigned long long)deadline_after(1000, 45000, -1),
           (unsigned long long)deadline_after(1000, 64300, -1), (unsigned long long)deadline_after(1000, 150000, -1),
           (unsigned long long)deadline_after(1000, 64300, 120000));
    setenv("MADEIRA_DOCK_LICENCE_WAIT", "0", 1);
    printf(" %llu\n", (unsigned long long)deadline_after(1000, 64300, -1));
    return 0;
}
'''
        cc = shutil.which("cc") or shutil.which("clang")
        if cc:
            (t / "h.c").write_text(harness)
            b = subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-variable", str(t / "h.c"), "-o", str(t / "h")],
                               capture_output=True, text=True)
            check("the deadline code compiles on the host (C11, warnings are errors)", b.returncode == 0, b.stderr[-1200:])
            if b.returncode == 0:
                env = {k: v for k, v in os.environ.items() if k != "MADEIRA_DOCK_LICENCE_WAIT"}
                out = subprocess.run([str(t / "h")], capture_output=True, text=True, env=env).stdout.split()
                check("sign-in at 1 s and 45 s: 90 s; at 64 s (444TS8): 109 s; at 150 s: the 180 s cap; a second sign-in moves nothing; the "
                      "switch 0: 90 s", out == ["90000", "90000", "109300", "180000", "109300", "90000"], out)
        else:
            print("skip the host compile: no C compiler")

print("PASS: a late sign-in gets time for the licence list" if ok else "FAILED: Dock licence wait")
sys.exit(0 if ok else 1)
