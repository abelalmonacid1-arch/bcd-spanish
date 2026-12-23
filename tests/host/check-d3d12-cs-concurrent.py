#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""cs-concurrent = 1 (off unless set): the compute encoder a dispatch opens is concurrent between barriers
(madeira-d3d12/src/pe/madeira_d3d12.c; from upstream Madeira's codex/d3d12-consolidation, 984ed082 and 826a9678, opt-in there too).

D3D12 orders dispatches only at a UAV or transition barrier, and every barrier ends the compute encoder here; a serial Metal
encoder still makes each dispatch wait for the one before it. With the switch the encoder exec_dispatch opens is created with
MTLDispatchTypeConcurrent, except in fence-chain mode 6, which keeps the encoder open across barriers. A game that relies on the
order of two dispatches with no barrier between them would render wrongly, so it stays off unless set.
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
            print("     " + str(detail)[:2000])


SRC = (R / "madeira-d3d12/src/pe/madeira_d3d12.c").read_text()
disp = SRC[SRC.index("static void exec_dispatch(struct mad_exec *e, const struct mad_cmd *c) {"):]
disp = disp[:disp.index("\n}\n")]
a = disp.index("        LONG cs_concurrent = InterlockedCompareExchange(&g_cs_concurrent, 0, 0);")
CALL = "        e->cenc = MTLCommandBuffer_computeCommandEncoder(e->cb, cs_concurrent > 0 && e->mode != 6); if (e->cenc) g_enc_seq++;\n"
fn = disp[a:disp.index(CALL)]   # the statements that read the switch, as they stand in exec_dispatch

# --- on the host ----------------------------------------------------------------
HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
typedef int LONG;
static int g_key = -1, g_reads, g_logs, g_race;
static LONG InterlockedCompareExchange(volatile LONG *p, LONG x, LONG c);
static long long mad_cfg_int_pe(const char *key, long long dflt) {
    g_reads++;
    if (strcmp(key, "cs-concurrent")) { puts("wrong key"); exit(1); }
    return g_key == -1000 ? dflt : g_key;
}
static void d3d12_log(const char *fmt, ...) { (void)fmt; g_logs++; }
static volatile LONG g_cs_concurrent = -1;
struct mad_exec { int mode; };
/* the statements of exec_dispatch that decide the encoder's kind, and the second argument it passes */
static int encoder_is_concurrent(struct mad_exec *e) {
''' + fn + r'''
    return cs_concurrent > 0 && e->mode != 6;
}
static int mad_cs_concurrent(void) { struct mad_exec e = { 0 }; return encoder_is_concurrent(&e); }
/* the second argument of the compare-exchange that publishes: a racing thread may have published first */
static LONG InterlockedCompareExchange(volatile LONG *p, LONG x, LONG c) {
    LONG o;
    if (g_race && c == -1 && *p == -1) { g_race = 0; *p = 1; }   /* another thread read the same file and won */
    o = *p; if (o == c) *p = x; return o;
}
int main(int argc, char **argv) {
    int mode, expect_on, fails = 0, i;
    g_key = argc > 1 ? atoi(argv[1]) : -1000;
    expect_on = argc > 1 && atoi(argv[1]) != 0;
    if (argc > 2) {   /* the race: this thread reads the switch as set while another publishes 1 first */
        g_race = 1;
        if (mad_cs_concurrent() != 1 || g_logs != 0 || g_reads != 1) { puts("FAILED race"); return 1; }
        puts("race: the loser takes the published value and prints nothing");
        return 0;
    }
    for (i = 0; i < 3; i++)
        for (mode = 0; mode <= 6; mode++) {
            struct mad_exec ex = { mode };
            int concurrent = encoder_is_concurrent(&ex);
            if (concurrent != (expect_on && mode != 6)) { printf("FAILED mode %d\n", mode); fails++; }
        }
    if (g_reads != 1) { printf("FAILED: %d reads\n", g_reads); fails++; }
    if (g_logs != (expect_on ? 1 : 0)) { printf("FAILED: %d log lines\n", g_logs); fails++; }
    printf(fails ? "FAILED\n" : expect_on ? "on: concurrent in modes 0-5, serial in mode 6, read once, one line\n" : "off: serial in every mode, read once, no line\n");
    return fails ? 1 : 0;
}
'''
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if cc:
    with tempfile.TemporaryDirectory() as tmp:
        c = pathlib.Path(tmp) / "t.c"
        c.write_text(HARNESS)
        exe = pathlib.Path(tmp) / "t"
        r = subprocess.run([cc, "-O1", "-Wall", "-Werror", "-Wno-unused-function", "-o", str(exe), str(c)], capture_output=True, text=True)
        check("the switch's function compiles on the host", r.returncode == 0, r.stderr[-3000:])
        if r.returncode == 0:
            for argv, label, want in (([], "unset", "off:"), (["0"], "0", "off:"), (["1"], "1", "on:"), (["2"], "2", "on:"), (["-1"], "-1", "on:")):
                run = subprocess.run([str(exe)] + argv, capture_output=True, text=True)
                print("     [key %s] %s" % (label, run.stdout.strip().splitlines()[-1] if run.stdout.strip() else run.stderr.strip()))
                check("switch %s: %s" % (label, "concurrent except in mode 6" if want == "on:" else "serial encoders, as before"),
                      run.returncode == 0 and run.stdout.strip().startswith(want))
            run = subprocess.run([str(exe), "1", "race"], capture_output=True, text=True)
            check("two first readers at once agree, and only the one that published prints", run.returncode == 0, run.stdout)
else:
    print("note: no host C compiler; the function was not run")

sys.exit(0 if ok else 1)
