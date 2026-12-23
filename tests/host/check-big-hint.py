#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Last of Us Part I's sixteen 512 GB reservations: the exact-hint experiment (round 634).

tlou-i.exe (Send Logs 24TC8Y and W5M7YN, builds 579 and 580; S0M36P and 8GRXB9, build 630; four starts of build 633) asks for a
512 GB MEM_RESERVE at 0x1000000000 + n * 0x8000000000, n = 0..15 ("[jumbo#1]".."[jumbo#16]"), takes none of the answers and stops itself
("HALT: Coudln't find any available virtual memory start addresses after 16 tries", Memory::FindAvailableVirtualMemoryStartAddress, an int3,
exit 0x80000003). The key, default off:
  - env.MADEIRA_BIG_HINT_EXACT = 1: a reserve of 256 GB or more at a named address that ends above the address space is answered with that
    address, backed by nothing ([big-hint] lines); a commit inside is refused, a query says reserved, a release forgets it.

build/ntdll-unix/ios_big_hint.h is compiled on the host and its functions are run.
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


header = root / "build/ntdll-unix/ios_big_hint.h"

# ---------------------------------------------------------------- the header, compiled on the host
harness = r'''
#include <stdio.h>
#include <stdint.h>
#include "ios_big_hint.h"
static int fails;
#define EXPECT(c, what) do { if (!(c)) { printf("FAIL %s\n", what); fails++; } } while (0)
int main(void)
{
    const uint64_t limit = 0x8000000000ULL;   /* user space of an iOS 27 map: [jumbo#1] user_space_limit 0x8000000000 */
    const uint64_t real = 0x7000000000ULL;    /* ios_big_hint_real_lo: the JIT pool's RW alias starts there; BCD's memory is above it */
    const uint64_t g512 = 0x8000000000ULL;
    const uintptr_t me = 0x10a91c000, other = 0x108dd8000;
    struct ios_big_hint t[IOS_BIG_HINT_MAX];
    unsigned n = 0, i;
    uint64_t sz = 0;

    /* the sixteen requests of the logs: hint 0x1000000000 + i * 0x8000000000, 512 GB, every one ends above the map */
    for (i = 0; i < 16; i++)
    {
        uint64_t hint = 0x1000000000ULL + i * 0x8000000000ULL;
        char what[80];
        snprintf(what, sizeof what, "request %u (hint 0x%llx) is wanted", i + 1, (unsigned long long)hint);
        EXPECT(ios_big_hint_wanted(hint, g512, limit, real), what);
    }
    /* BCD 2026-12-16. TLOU II, 512 GiB at 64 GiB and then 576 GiB. */
    EXPECT(ios_big_hint_keep_conflict(1, 0x1000000000ULL, g512, 0x7fffffff0000ULL), "large host can retry at a real address");
    EXPECT(!ios_big_hint_keep_conflict(1, 0x1000000000ULL, g512, limit), "no room on narrow devices");
    EXPECT(!ios_big_hint_keep_conflict(0, 0x1000000000ULL, g512, UINT64_MAX), "no change by default");
    EXPECT(!ios_big_hint_keep_conflict(2, 0x1000000000ULL, g512, UINT64_MAX), "unchanged mode two");
    EXPECT(!ios_big_hint_keep_conflict(3, 0x1000000000ULL, g512, UINT64_MAX), "unchanged mode three");
    EXPECT(!ios_big_hint_keep_conflict(1, UINT64_MAX - 0xffff, g512, UINT64_MAX), "no wrapping");
    EXPECT(!ios_big_hint_keep_conflict(1, 0x1000000000ULL, 0x100000000ULL, UINT64_MAX), "ordinary fallback unchanged");
    /* not wanted: no hint, below 64 GB, off the 64 KB granularity, a size under 256 GB, a size off the page, a range that wraps */
    EXPECT(!ios_big_hint_wanted(0, g512, limit, real), "no hint: the placement code picks");
    EXPECT(!ios_big_hint_wanted(0x140000000ULL, g512, limit, real), "a hint below 64 GB lies in what BCD maps there");
    EXPECT(!ios_big_hint_wanted(0xfffff0000ULL, g512, limit, real), "...just under 64 GB too");
    EXPECT(!ios_big_hint_wanted(0x1000001000ULL, g512, limit, real), "a hint off the 64 KB granularity is not one a program names");
    EXPECT(!ios_big_hint_wanted(0x1000000000ULL, 0x2000000000ULL, limit, real), "128 GB is not a block this experiment answers");
    EXPECT(!ios_big_hint_wanted(0x1000000000ULL, 0x3ffffff000ULL, limit, real), "just under 256 GB is not either");
    EXPECT(!ios_big_hint_wanted(0x1000000000ULL, g512 + 0x800, limit, real), "a size off the page");
    EXPECT(!ios_big_hint_wanted(0xffffffff00000000ULL, g512, limit, real), "a range that wraps");
    /* a request that fits the map is left to the placement code */
    EXPECT(!ios_big_hint_wanted(0x1000000000ULL, 0x4000000000ULL, limit, real), "256 GB at 64 GB ends at 320 GB: it fits, not wanted");
    EXPECT(ios_big_hint_wanted(0x1000000000ULL, 0x4000000000ULL, 0x4000000000ULL, real), "...but a map of 256 GB cannot hold it");
    /* a hint in the part of the map BCD works in is real memory, even when the range runs past the map */
    EXPECT(!ios_big_hint_wanted(0x7800000000ULL, 0x4000000000ULL, limit, real), "256 GB at 0x7800000000: the base is real memory");
    EXPECT(!ios_big_hint_wanted(real, g512, limit, real), "...from the floor of the real part up");
    EXPECT(ios_big_hint_wanted(real - 0x10000, g512, limit, real), "...and just under it the base is virtual");
    /* the 63 GB maps of iOS 26 and older: the same sixteen */
    EXPECT(ios_big_hint_wanted(0x1000000000ULL, g512, 0xfc0000000ULL, 0xfc0000000ULL), "a 63 GB map: wanted");

    /* the virtual part of a range: below the real part, or beyond the map */
    EXPECT(ios_big_hint_virtual(0x1000000000ULL, limit, real), "64 GB is virtual");
    EXPECT(ios_big_hint_virtual(0x6ffffff000ULL, limit, real), "just under the pool's alias is virtual");
    EXPECT(!ios_big_hint_virtual(0x7047ff0000ULL, limit, real), "the pool's alias itself is real (it ends at the usable floor)");
    EXPECT(!ios_big_hint_virtual(real, limit, real), "the real part starts at the floor");
    EXPECT(!ios_big_hint_virtual(0x7c00000000ULL, limit, real), "the FEX arena is real");
    EXPECT(!ios_big_hint_virtual(0x7ffffff000ULL, limit, real), "the last page of the map is real");
    EXPECT(ios_big_hint_virtual(limit, limit, real), "beyond the map is virtual");

    /* the table */
    for (i = 0; i < 8; i++)
        EXPECT(ios_big_hint_add(t, &n, 0x1000000000ULL + i * g512, g512, 4, me) == 0, "eight adjacent ranges fit");
    EXPECT(n == 8, "eight ranges");
    EXPECT(ios_big_hint_add(t, &n, 0x1000000000ULL + 8 * g512, g512, 4, me) == -1, "the ninth: the table is full");
    EXPECT(ios_big_hint_find(t, n, 0x1000000000ULL, me, limit, real) == 0, "the first base is in range 0");
    EXPECT(ios_big_hint_find(t, n, 0x6ffffff000ULL, me, limit, real) == 0, "...and so is the last virtual page below the real part");
    EXPECT(ios_big_hint_find(t, n, 0x7000000000ULL, me, limit, real) == -1, "the JIT pool's alias inside range 0 is not found");
    EXPECT(ios_big_hint_find(t, n, 0x7048000000ULL, me, limit, real) == -1, "BCD's own memory inside range 0 is not found");
    EXPECT(ios_big_hint_find(t, n, 0x7c00000000ULL, me, limit, real) == -1, "...the FEX arena neither");
    EXPECT(ios_big_hint_find(t, n, 0x8000000000ULL, me, limit, real) == 0, "beyond the map, range 0 goes on");
    EXPECT(ios_big_hint_find(t, n, 0x9000000000ULL - 1, me, limit, real) == 0, "the last byte of range 0");
    EXPECT(ios_big_hint_find(t, n, 0x9000000000ULL, me, limit, real) == 1, "the first byte of range 1");
    EXPECT(ios_big_hint_find(t, n, 0x9000000000ULL, other, limit, real) == -1, "another process does not see it");
    EXPECT(ios_big_hint_find(t, n, 0xfffffffffULL, me, limit, real) == -1, "just below the first range");
    EXPECT(ios_big_hint_find(t, n, 0x1000000000ULL + 8 * g512, me, limit, real) == -1, "just above the last range");
    EXPECT(!ios_big_hint_forget(t, &n, 0x9000000000ULL, other, &sz), "another process cannot release it");
    EXPECT(!ios_big_hint_forget(t, &n, 0x9000010000ULL, me, &sz), "an address inside a range is not its base");
    EXPECT(n == 8, "...and nothing was forgotten");
    EXPECT(ios_big_hint_forget(t, &n, 0x9000000000ULL, me, &sz) == 1 && sz == g512 && n == 7, "the base of range 1 is forgotten with its size");
    EXPECT(ios_big_hint_find(t, n, 0x9000000000ULL, me, limit, real) == -1, "...and no longer found");
    EXPECT(ios_big_hint_find(t, n, 0x11000000000ULL, me, limit, real) >= 0, "...while the next range is");
    EXPECT(ios_big_hint_add(t, &n, 0x9000000000ULL, g512, 4, me) == 0, "the freed place can be asked for again");
    n = 0;
    EXPECT(ios_big_hint_add(t, &n, 0x1000000000ULL, g512, 4, me) == 0, "one range");
    EXPECT(ios_big_hint_add(t, &n, 0x5000000000ULL, g512, 4, other) == -1, "an overlapping range is refused, whoever asks");
    EXPECT(ios_big_hint_add(t, &n, 0xfffffffffff00000ULL, 0x200000, 4, me) == -1, "a range that wraps is refused");
    EXPECT(ios_big_hint_add(t, &n, 0x1000000000ULL, 0, 4, me) == -1, "an empty range is refused");
    /* build 635: the reserve loop of tlou-i-l.exe from [jumbo-code] of the owner's build-634 log (return address 0x1233b3d89; the
     * global at 0x126649c40, as objdump resolves `add rbx, [rip + 0x3295ec6]` at 0x1233b3d73) */
    {
        static const unsigned char loop[IOS_BIG_HINT_TLOU_LEN] = {
            0x48, 0xba, 0x00, 0x00, 0x00, 0x00, 0x80, 0x00, 0x00, 0x00, 0x48, 0xc1, 0xe3, 0x27, 0x41, 0xb9, 0x04, 0x00, 0x00, 0x00,
            0x48, 0x03, 0x1d, 0xc6, 0x5e, 0x29, 0x03, 0x41, 0xb8, 0x00, 0x20, 0x00, 0x00, 0x48, 0x8b, 0xcb, 0xff, 0x15, 0xef, 0x6d,
            0x56, 0x02, 0x48, 0x3b, 0xc3, 0x75 };
        unsigned char bad[IOS_BIG_HINT_TLOU_LEN];
        uint64_t g = 0;
        unsigned k;
        EXPECT(ios_big_hint_tlou_loop(loop, 0x1233b3d89ULL, &g) && g == 0x126649c40ULL, "the loop of the log is recognised and its global found");
        for (k = 0; k < IOS_BIG_HINT_TLOU_LEN; k++)
        {
            char what[80];
            if (k >= 23 && k <= 26) continue;   /* the global's displacement */
            if (k >= 38 && k <= 41) continue;   /* the call's displacement */
            for (i = 0; i < IOS_BIG_HINT_TLOU_LEN; i++) bad[i] = loop[i];
            bad[k] ^= 0x01;
            snprintf(what, sizeof what, "a loop with byte %u changed is not taken", k);
            EXPECT(!ios_big_hint_tlou_loop(bad, 0x1233b3d89ULL, &g), what);
        }
        EXPECT(ios_big_hint_tlou_seed(0x7400000000ULL) + 0x8000000000ULL == 0x7400000000ULL,
               "the seed makes try 1 (n = 1) ask for the moved base, wrapping below zero");
        EXPECT(ios_big_hint_tlou_seed(0x7400000000ULL) + 0 * 0x8000000000ULL != 0x1000000000ULL, "...and try 0 can never ask for 64 GB again");
    }
    /* build 644: the game's 1 GB slots (tlou-i-l.exe 0x1403b58b8), from the owner's build-643 log: base 0x7800000000, slot 16 asked for at
     * 0x7c00000000 (the emulator's arena), the 5 GB CPU area at slot 0, the process heap's growing commits at slot 11 */
    {
        uint64_t seen[IOS_BIG_HINT_TLOU_SLOTS / 64] = { 0 };
        const uint64_t b = 0x7800000000ULL;
        EXPECT(ios_big_hint_tlou_slot(b, b, 30) == 0, "the base is slot 0");
        EXPECT(ios_big_hint_tlou_slot(b, 0x7980000000ULL, 30) == 6, "0x7980000000 (the 1 GB CPU area after the 5 GB one) is slot 6");
        EXPECT(ios_big_hint_tlou_slot(b, 0x7ac0000000ULL, 30) == 11, "0x7ac0000000 is slot 11");
        EXPECT(ios_big_hint_tlou_slot(b, 0x7bc0000000ULL, 30) == 15, "0x7bc0000000 (the PSO pre-loading heap) is slot 15");
        EXPECT(ios_big_hint_tlou_slot(b, 0x7c00000000ULL, 30) == 16, "0x7c00000000, where build 643 hung, is slot 16");
        EXPECT(ios_big_hint_tlou_slot(b, 0x7bffffffffULL, 30) == 15, "the last byte before it is still slot 15");
        EXPECT(ios_big_hint_tlou_slot(b, b + g512 - 1, 30) == 511, "the last byte of the area is slot 511");
        EXPECT(ios_big_hint_tlou_slot(b, b + g512, 30) == -1, "the first byte after the area is outside it");
        EXPECT(ios_big_hint_tlou_slot(b, b - 1, 30) == -1, "the byte before the base is outside it");
        EXPECT(ios_big_hint_slot_first(seen, 11) == 1, "slot 11's first commit is new");
        EXPECT(ios_big_hint_slot_first(seen, 11) == 0, "...its second (the heap growing) is not");
        EXPECT(ios_big_hint_slot_first(seen, 63) == 1 && ios_big_hint_slot_first(seen, 64) == 1, "slots 63 and 64 sit in different words");
        EXPECT(ios_big_hint_slot_first(seen, 511) == 1 && ios_big_hint_slot_first(seen, 511) == 0, "the last slot");
        EXPECT(ios_big_hint_slot_first(seen, 512) == -1 && ios_big_hint_slot_first(seen, -1) == -1, "slots outside the area are refused");
        EXPECT(ios_big_hint_tlou_slot(0x7400000000ULL, 0x7c00000000ULL, 30) == 32, "a 32 GB block at 0x7400000000: the arena starts at slot 32");
        /* build 646, mode 3: 64 MB slots; the area the game sees is 32 GB of slots, its 512 GB reservation unchanged */
        EXPECT(ios_big_hint_tlou_slot(b, 0x7c00000000ULL, 26) == 256, "64 MB slots: 0x7c00000000 is slot 256");
        EXPECT(ios_big_hint_tlou_slot(b, b + 0x4000000ULL * 511 + 0x3ffffff, 26) == 511, "...the last byte of slot 511");
        EXPECT(ios_big_hint_tlou_slot(b, b + 0x4000000ULL * 512, 26) == -1, "...and past 32 GB there is no slot");
        EXPECT(ios_big_hint_tlou_slot(0x7400000000ULL, 0x7bffffffffULL, IOS_BIG_HINT_TLOU_SMALL_SHIFT) == 511,
               "a 32 GB block at 0x7400000000 holds all 512 slots of 64 MB: the last byte before the arena is slot 511");
        EXPECT(ios_big_hint_tlou_slot(0x7400000000ULL, 0x7c00000000ULL, IOS_BIG_HINT_TLOU_SMALL_SHIFT) == -1,
               "...and the arena's first byte is in no slot (the game's own 512-slot limit comes first)");
    }
    /* build 646: the six sites, each changing exactly one byte from the 1 GB value to the 64 MB one */
    {
        unsigned k;
        for (k = 0; k < 6; k++)
        {
            const struct ios_big_hint_site *t = &ios_big_hint_tlou_sites[k];
            uint8_t bad[7];
            unsigned j;
            EXPECT(t->at < t->len && t->len <= 7, "a site's changed byte lies inside its instruction");
            EXPECT(ios_big_hint_site_matches(k, t->old), "a site matches its own bytes");
            for (j = 0; j < t->len; j++) bad[j] = t->old[j];
            bad[t->at] = t->new_byte;
            EXPECT(!ios_big_hint_site_matches(k, bad), "a site already patched does not match again (never patched twice)");
        }
        EXPECT(!ios_big_hint_site_matches(6, ios_big_hint_tlou_sites[0].old), "there is no seventh site");
    }
    if (!fails) printf("header-ok\n");
    return fails != 0;
}
'''
cc = shutil.which("cc") or shutil.which("clang")
if cc:
    with tempfile.TemporaryDirectory() as tmp:
        c = Path(tmp) / "t.c"
        c.write_text(harness)
        exe = Path(tmp) / "t"
        b = subprocess.run([cc, "-Wall", "-Werror", "-I", str(header.parent), "-o", str(exe), str(c)], capture_output=True, text=True)
        check("the header compiles on the host (-Wall -Werror)", b.returncode == 0, b.stderr)
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            check("the sixteen requests are wanted, what fits or is unnamed is not, the table keeps ranges apart",
                  r.returncode == 0 and "header-ok" in r.stdout, r.stdout)
else:
    check("a C compiler is there for the host compile", False)

print("PASS: big hint" if ok else "FAILED: big hint")
sys.exit(0 if ok else 1)
