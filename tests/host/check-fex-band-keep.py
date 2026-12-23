#!/usr/bin/env python3
"""env.MADEIRA_FEX_BAND_KEEP_MB: the steer valve may not take the lowest N MB of the FEX arena.

No Rest for the Wicked, build 574, log 0M4SJD (2026-10-20): the game made 24 reservations of 511 MB
([bigres] ... total=12287 MB), the steer valve (ml168/ml170) placed them in [0x7c00000000,
0x8000000000), which is also the emulator's arena (ml799, FEX_ONLY: a request is served from it
when it lies inside it, and the valve's [0x7c00000000, host limit) does), and fragmentation left no
4 MB-aligned gap there: "[va-scan] FAILED window=0x7c00000000..0x8000000000 size=0x400000", then
"[alloc-fail] ml798 FEXAlloc could not allocate bytes=0x1748", a trap in libarm64ecfex.dll and exit
c000001d. With the key the valve's first attempt starts N MB above the arena's base.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
src = (R / "build/ntdll-unix/virtual_ios.c").read_text()
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok = ok and bool(cond)


start = src.index("static ULONG_PTR ios_steer_floor( void )")
fn = src[start:src.index("\n}\n", start) + 3]


cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    print("SKIP host run: no C compiler")
else:
    harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
typedef uintptr_t ULONG_PTR;
static int lines;
#define dprintf(fd, ...) (lines++)
static const ULONG_PTR ios_steer_slot = 0x7C00000000;
static ULONG_PTR ios_fex_arena_base_unix, ios_fex_arena_end_unix;
''' + fn + r'''
static int fails;
static void expect( const char *what, ULONG_PTR got, ULONG_PTR want, int want_lines )
{
    if (got != want || lines != want_lines)
    {
        printf( "FAIL %s: bound 0x%llx (want 0x%llx), %d log lines (want %d)\n", what,
                (unsigned long long)got, (unsigned long long)want, lines, want_lines );
        fails++;
    }
}
int main( int argc, char **argv )
{
    int i;
    ULONG_PTR r;
    const char *mode = argc > 1 ? argv[1] : "";
    if (!strcmp( mode, "off" ))
    {
        ios_fex_arena_base_unix = 0x7c00000000ull; ios_fex_arena_end_unix = 0x8000000000ull;
        for (i = 0; i < 3; i++) r = ios_steer_floor();
        expect( "off", r, 0x7c00000000ull, 0 );
    }
    else if (!strcmp( mode, "on" ))
    {
        ios_fex_arena_base_unix = 0x7c00000000ull; ios_fex_arena_end_unix = 0x8000000000ull;
        for (i = 0; i < 5; i++) r = ios_steer_floor();
        expect( "on 6144", r, 0x7d80000000ull, 1 );
    }
    else if (!strcmp( mode, "huge" ))
    {
        ios_fex_arena_base_unix = 0x7c00000000ull; ios_fex_arena_end_unix = 0x8000000000ull;
        r = ios_steer_floor();
        expect( "past the arena", r, 0x8000000000ull, 1 );
    }
    else if (!strcmp( mode, "otherarena" ))
    {
        ios_fex_arena_base_unix = 0x7d00000000ull; ios_fex_arena_end_unix = 0x8000000000ull;
        for (i = 0; i < 4; i++) r = ios_steer_floor();
        expect( "arena at 0x7d00000000", r, 0x7c00000000ull, 1 );
    }
    else if (!strcmp( mode, "noarena" ))
    {
        r = ios_steer_floor();
        expect( "no arena yet", r, 0x7c00000000ull, 0 );
        ios_fex_arena_base_unix = 0x7c00000000ull; ios_fex_arena_end_unix = 0x8000000000ull;
        r = ios_steer_floor();
        expect( "arena arrives", r, 0x7d80000000ull, 1 );
    }
    if (!fails) printf( "harness ok\n" );
    return fails != 0;
}
'''
    with tempfile.TemporaryDirectory() as tmp:
        c = os.path.join(tmp, "t.c")
        exe = os.path.join(tmp, "t")
        open(c, "w").write(harness)
        b = subprocess.run([cc, "-std=gnu99", "-Wall", "-Werror", "-Wno-unused-function", "-o", exe, c],
                           capture_output=True, text=True)
        check("the function builds on the host", b.returncode == 0)
        if b.returncode:
            print(b.stderr[-2000:])
        else:
            def run(mode, value):
                env = dict(os.environ)
                env.pop("MADEIRA_FEX_BAND_KEEP_MB", None)
                if value is not None:
                    env["MADEIRA_FEX_BAND_KEEP_MB"] = value
                r = subprocess.run([exe, mode], capture_output=True, text=True, env=env)
                return r.returncode == 0, (r.stdout + r.stderr).strip()

            res = {v: run("off", v) for v in (None, "", "0", "abc", " 6144", "-5", "0x1800")}
            check("off (unset, '', '0', 'abc', ' 6144', '-5', '0x1800'): the bound is 0x7c00000000 and nothing is logged",
                  all(good for good, _ in res.values()))
            for v, (good, out) in res.items():
                if not good:
                    print("   ", repr(v), out)
            good, out = run("on", "6144")
            check("6144: the bound is 0x7d80000000 and one line is logged however often it is asked", good)
            if not good:
                print(out)
            good, out = run("huge", "99999999999999999999")
            check("a value past the arena closes the band to the valve (bound = the arena's end)", good)
            if not good:
                print(out)
            good, out = run("otherarena", "6144")
            check("an arena at 0x7d00000000: not applied, the bound stays 0x7c00000000, one line", good)
            if not good:
                print(out)
            good, out = run("noarena", "6144")
            check("no arena yet: the bound is the slot and nothing is latched; it applies once the arena exists", good)
            if not good:
                print(out)


print("PASS: FEX band keep" if ok else "FAILED: FEX band keep")
sys.exit(0 if ok else 1)
