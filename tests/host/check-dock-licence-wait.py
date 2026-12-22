#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Dock's licence wait: a late Steam sign-in still gets time for the licence list (round 630, agent U S3).

444TS8: the sign-in took 64 s of the Dock's 90 s, the licence list had 26 s and the start ended with code 34.

Checks:
  - CI runs this check;
  - Dock source (madeira-dock/ of this tree or ~/madeira-bcd/madeira-dock; skipped without it): src/session.c's licence loop runs to
    a deadline that starts at 90 s, moves it only at the first sign-in, only later, to 45 s after it and never past 180 s from the
    logon start, with one report field; the tick bound covers 180 s at 20 ms a tick; the switch MADEIRA_DOCK_LICENCE_WAIT=0 keeps
    the 90 s;
  - the host compiles with build/madeira-dock/build.sh's flags (warnings are errors), where llvm-mingw is at hand;
  - the deadline's arithmetic, taken from session.c and compiled on the host: a sign-in at 1 s or 45 s keeps 90 s, 64 s
    (444TS8) gets 109 s, 150 s gets the 180 s cap, a second sign-in moves nothing, the switch 0 keeps 90 s;
  - the catalog lists the switch, default on.
"""
from pathlib import Path
import os, re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-dock-licence-wait.py" in wf)
dk = (root / "app/Madeira/MadeiraDock.swift").read_text()
allowed = dk[dk.index("static let reportAllowed: Set<String> = ["):]
allowed = allowed[:allowed.index("]")]
check("the app keeps the report field session-licence-wait-ms (fields outside reportAllowed never reach the log)",
      '"session-licence-wait-ms"' in allowed)
cat = (root / "build/tools/gen-config-catalog.py").read_text()
check("the catalog lists env.MADEIRA_DOCK_LICENCE_WAIT, default on",
      re.search(r'"env\.MADEIRA_DOCK_LICENCE_WAIT": \{[^}]*"default": "1"', cat, re.S) is not None)

dock = next((d for d in (root / "madeira-dock", Path.home() / "madeira-bcd/madeira-dock") if (d / "src/session.c").is_file()), None)
if dock is None:
    print("skip: the Dock source is not at hand (madeira-dock submodule)")
else:
    with tempfile.TemporaryDirectory(prefix="madeira-dock-licence-") as td:
        t = Path(td)
        once = (dock / "src/session.c").read_text()
        check("session.c carries the licence-wait marker", "madeira-bcd: licence-wait-v1" in once)
        loop = once[once.index("    uint64_t deadline = begin + 90000;\n"):]
        loop = loop[:loop.index("\n    if (blips) o->event(")]
        check("the loop runs to a deadline that starts at 90 s, with a tick bound for 180 s at 20 ms",
              "for (unsigned tick = 0; tick < 9000 && o->now_ms() < deadline; ++tick) {" in loop and "o->sleep_ms(20);" in loop
              and "o->now_ms() - begin < 90000" not in once)
        moved = loop[loop.index("if (!deadline_moved) {"):]
        moved = moved[:moved.index("\n                }\n") + 18]
        check("the deadline moves only at the first sign-in, only later, to 45 s after it, capped at 180 s from the logon start, with one report field",
              loop.count("deadline = want < cap ? want : cap;") == 1 and "uint64_t want = now + 45000, cap = begin + 180000;" in moved
              and "deadline_moved = true;" in moved and "if (want > deadline) {" in moved
              and 'o->event("session-licence-wait-ms", (int32_t)(deadline - begin));' in moved
              and loop.index("online_at = now;") < loop.index("if (!deadline_moved) {"))
        check("MADEIRA_DOCK_LICENCE_WAIT=0 keeps the 90 s (the deadline counts as moved from the start)",
              'const char *licence_wait = getenv("MADEIRA_DOCK_LICENCE_WAIT");' in once
              and 'bool deadline_moved = licence_wait && !strcmp(licence_wait, "0");' in once)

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

        mingw = next((m for m in (root / "toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin",
                                  Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin")
                      if (m / "x86_64-w64-mingw32-clang").exists()), None)
        if mingw:
            b = subprocess.run([str(mingw / "x86_64-w64-mingw32-clang"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-cast-function-type",
                                "-o", str(t / "dockhost.exe")] + sorted(str(f) for f in (dock / "src").glob("*.c")) + ["-ladvapi32"],
                               capture_output=True, text=True)
            check("the host compiles with build/madeira-dock/build.sh's flags",
                  b.returncode == 0 and (t / "dockhost.exe").is_file(), b.stderr[-1500:])
        else:
            print("skip the Dock compile: no llvm-mingw at hand")

print("PASS: a late sign-in gets time for the licence list" if ok else "FAILED: Dock licence wait")
sys.exit(0 if ok else 1)
