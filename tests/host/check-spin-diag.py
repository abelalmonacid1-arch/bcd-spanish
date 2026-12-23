#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[spin] ml1140: a guest thread that makes millions of the same cheap call a second (round 579); no Wine runs.

Stardew Valley (BD8079, S4QB4S, XK1A2J, build 576): the .NET runtime's threads call GetLastError / SetLastError 12-19 million
times a second before any window exists; [xp-api-top] names only the callee, [thread-sample] puts the loop in
coreclr.dll+0x22f40..0x25555, and the older [spin] ml677 snapshot (one 4 KB host-pc window) never fired. The new look keys on
the xprobe's own call-rate numbers and logs the thread's registers, the x86 code around the guest RIP and the return addresses
on the x86 stack, once per streak.
"""
from pathlib import Path
import os, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
path = root / "build/ntdll-unix/server_ios.c"
src = path.read_text()
ok = True


def check(what, cond, extra=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + ("" if cond or not extra else "  -- " + extra))
    ok &= bool(cond)


# ------------------------------------------------------------------ the region
region = src[src.index("/* spin-test:begin"):src.index("/* spin-test:end */")]
harness = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
""" + region + r"""
static int fails;
#define EXPECT(c, what) do { if (!(c)) { printf("FAIL %s\n", what); fails++; } } while (0)
static const char *kind( const char *hex )
{
    unsigned char b[8]; unsigned v; int i = 0;
    while (i < 8 && sscanf( hex + i * 3, "%2x", &v ) == 1) b[i++] = (unsigned char)v;
    return ios_spin_call_kind( b );
}
int main( void )
{
    struct ios_spin_state s;
    int i, r;
    memset( &s, 0, sizeof(s) );
    /* below the rate, below the share, no target: nothing, and the streak is kept at zero */
    for (i = 0; i < 30; i++) EXPECT( ios_spin_step( &s, 4.9e6, 0x1234, 0.99 ) == 0, "below the rate" );
    for (i = 0; i < 30; i++) EXPECT( ios_spin_step( &s, 2.0e7, 0x1234, 0.79 ) == 0, "below the share" );
    for (i = 0; i < 30; i++) EXPECT( ios_spin_step( &s, 2.0e7, 0, 0.99 ) == 0, "no top target" );
    EXPECT( s.streak == 0 && s.shots == 0, "nothing counted" );
    /* a streak: the first look on the 4th report, the second on the 20th, nothing else */
    for (i = 1; i <= 40; i++)
    {
        r = ios_spin_step( &s, 1.2e7, 0x1234, 0.95 );
        EXPECT( r == (i == 4 ? 1 : i == 20 ? 2 : 0), "the first look at report 4, the second at 20" );
    }
    EXPECT( s.shots == 2, "two looks for one streak" );
    /* a break resets; a new streak gets the third look, a fourth is never taken */
    EXPECT( ios_spin_step( &s, 1.0e6, 0x1234, 0.95 ) == 0 && s.streak == 0, "a slow second ends the streak" );
    for (i = 1; i <= 25; i++) { r = ios_spin_step( &s, 1.2e7, 0x1234, 0.95 ); EXPECT( r == (i == 4 ? 1 : 0), "third look at report 4 of a new streak" ); }
    EXPECT( s.shots == 3, "three looks" );
    ios_spin_step( &s, 0, 0, 0 );
    for (i = 1; i <= 40; i++) EXPECT( ios_spin_step( &s, 1.2e7, 0x1234, 0.95 ) == 0, "three looks a run, no more" );
    /* another target in the middle restarts the count */
    memset( &s, 0, sizeof(s) );
    for (i = 0; i < 3; i++) ios_spin_step( &s, 1.2e7, 0xaaaa, 0.95 );
    EXPECT( ios_spin_step( &s, 1.2e7, 0xbbbb, 0.95 ) == 0 && s.streak == 1 && s.callee == 0xbbbb, "a different top target starts again" );
    for (i = 2; i <= 3; i++) EXPECT( ios_spin_step( &s, 1.2e7, 0xbbbb, 0.95 ) == 0, "not yet" );
    EXPECT( ios_spin_step( &s, 1.2e7, 0xbbbb, 0.95 ) == 1, "the 4th report of the new target" );
    /* exactly the thresholds count */
    memset( &s, 0, sizeof(s) );
    for (i = 1; i <= 3; i++) ios_spin_step( &s, IOS_SPIN_RATE, 1, IOS_SPIN_SHARE );
    EXPECT( ios_spin_step( &s, IOS_SPIN_RATE, 1, IOS_SPIN_SHARE ) == 1, "exactly the rate and the share count" );

    /* round 624 (agent D3 S8, MIO): the CPU-streak trigger */
    {
        struct ios_spin_cpu c;
        int n, first = 0, second = 0, other = 0;

        memset( &c, 0, sizeof(c) );
        for (i = 0; i < 100; i++) EXPECT( ios_spin_cpu_step( &c, 320, 1, 0, 5000, 0 ) == 0, "no present counter: never" );
        for (i = 0; i < 100; i++) EXPECT( ios_spin_cpu_step( &c, 320, 2, 0, 5000, 1 ) == 0 && c.ms == 0, "two hot threads: never" );
        for (i = 0; i < 100; i++) EXPECT( ios_spin_cpu_step( &c, 320, 1, 1, 5000, 1 ) == 0 && c.ms == 0, "another busy thread: never" );
        for (i = 0; i < 100; i++) EXPECT( ios_spin_cpu_step( &c, 320, 1, 0, 99, 1 ) == 0 && c.ms == 0, "under 100 frames presented: never" );
        for (n = 1; n <= 200; n++)
        {
            int r = ios_spin_cpu_step( &c, 320, 1, 0, 5000, 1 );
            if (r == 1 && !first) first = n; else if (r == 2 && !second) second = n; else if (r) other++;
        }
        EXPECT( first == 13 && second == 63 && other == 0, "a pinned thread with no frame: the first look at 4.16 s, the second at 20.16 s, no more" );
        memset( &c, 0, sizeof(c) );
        for (n = 1; n <= 12; n++) ios_spin_cpu_step( &c, 320, 1, 0, 5000, 1 );
        EXPECT( ios_spin_cpu_step( &c, 320, 1, 0, 5001, 1 ) == 0 && c.ms == 0, "a frame presented ends the streak" );
        for (n = 1; n <= 12; n++) EXPECT( ios_spin_cpu_step( &c, 320, 1, 0, 5001, 1 ) == 0, "...and it starts again from 0" );
        EXPECT( ios_spin_cpu_step( &c, 320, 1, 0, 5001, 1 ) == 1, "...the 13th sample of the new streak is the look" );
    }

    /* return addresses */
    EXPECT( kind( "90 90 90 e8 10 20 30 40" ) && !strcmp( kind( "90 90 90 e8 10 20 30 40" ), "call rel32" ), "E8 rel32 (v-5)" );
    EXPECT( kind( "00 00 00 00 00 00 ff d0" ) != NULL, "FF D0: call rax" );
    EXPECT( kind( "00 00 ff 15 10 20 30 40" ) != NULL, "FF 15 disp32: call [rip+d]" );
    EXPECT( kind( "00 00 00 00 00 ff 50 08" ) != NULL, "FF 50 disp8: call [rax+8]" );
    EXPECT( kind( "00 00 00 00 00 ff 14 24" ) != NULL, "FF 14 24: call [rsp]" );
    EXPECT( kind( "00 ff 14 25 10 20 30 40" ) != NULL, "FF 14 25 disp32 (7 bytes): call [abs]" );
    EXPECT( kind( "00 00 00 ff 54 24 08 00" ) == NULL, "(a 4-byte FF 54 24 08 ending at byte 7 is the last four bytes, not these)" );
    EXPECT( kind( "00 00 00 00 ff 54 24 08" ) != NULL, "FF 54 24 08: call [rsp+8]" );
    EXPECT( kind( "00 00 ff 90 10 20 30 40" ) != NULL, "FF 90 disp32: call [rax+d]" );
    EXPECT( kind( "00 ff 94 24 10 20 30 40" ) != NULL, "FF 94 24 disp32: call [rsp+d]" );
    EXPECT( kind( "00 00 00 00 00 00 ff e0" ) == NULL, "FF E0 is jmp rax" );
    EXPECT( kind( "00 00 ff 25 10 20 30 40" ) == NULL, "FF 25 is jmp [rip+d]" );
    EXPECT( kind( "00 00 00 00 00 00 ff d8" ) == NULL, "FF D8 is call far (reg 3)" );
    EXPECT( kind( "00 00 00 e9 10 20 30 40" ) == NULL, "E9 is jmp rel32" );
    EXPECT( kind( "00 00 00 00 00 00 00 00" ) == NULL, "zeros" );
    EXPECT( kind( "00 00 00 00 00 ff 50 08" ) != NULL && kind( "00 00 00 00 00 ff 50 00" ) != NULL, "disp8 any value" );
    {
        char out[40];
        unsigned char b[3] = { 0x0a, 0xff, 0x00 };
        ios_spin_hex( b, 3, out );
        EXPECT( !strcmp( out, "0a ff 00" ), "hex dump" );
        ios_spin_hex( b, 0, out );
        EXPECT( out[0] == 0, "empty hex dump" );
    }
    printf( fails ? "FAILED %d\n" : "OK\n", fails );
    return fails != 0;
}
"""
with tempfile.TemporaryDirectory() as t:
    c = Path(t) / "spin.c"
    c.write_text(harness)
    exe = Path(t) / "spin"
    r = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wno-unused-function", "-fsanitize=address,undefined", str(c), "-o", str(exe)],
                       capture_output=True, text=True)
    check("the spin-test region compiles", r.returncode == 0, r.stderr[-800:])
    if r.returncode == 0:
        p = subprocess.run([str(exe)], capture_output=True, text=True, env={**os.environ, "ASAN_OPTIONS": "symbolize=0"})
        check("the streak rule and the return-address test pass on the host (ASan/UBSan)", p.returncode == 0 and p.stdout.strip().endswith("OK"),
              (p.stdout + p.stderr)[-1500:])

print("check-spin-diag: " + ("PASS" if ok else "FAIL"))
sys.exit(0 if ok else 1)
