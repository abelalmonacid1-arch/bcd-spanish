#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_UNITY_SMALL_VA: windows for a Unity player's 511 MB pieces inside the emulator's 4 GB arena
(build/ntdll-unix/ios_unity_va.h, the glue in virtual_ios.c; round 2026-11-17, K2/N112).

A Unity player reserves 12 to 34 pieces of 0x1ffff000 bytes (MEM_RESERVE, PAGE_NOACCESS, no address; 2 x 256 MB - 4 KB: it carves one
256 MB-aligned block out of each) and commits a few MB of each. On an install whose task map leaves BCD 4 to 5 GB of free address space
the first piece fits and the second does not. With the key, a 3 to 4.5 GB arena gets a small head at every 256 MB-aligned address when it
is made, and each piece is answered with one of them (highest first); a commit past the head, inside its window, gets a view at that
address when the address space is free and STATUS_NO_MEMORY when it is not. Default off; no effect in an arena of any other size.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
hdr_path = R / "build/ntdll-unix/ios_unity_va.h"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("  " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    print("SKIP host run: no C compiler")
else:
    harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ios_unity_va.h"

#define MB (1ULL << 20)
#define GB (1ULL << 30)

static void iv(struct ios_usva_iv *v, unsigned *n, uint64_t b, uint64_t e, int ours) { v[*n].base = b; v[*n].end = e; v[*n].ours = ours; (*n)++; }

int main(void)
{
    struct ios_usva_iv v[IOS_USVA_IV_MAX];
    struct ios_usva_slot slots[IOS_USVA_MAX];
    uint64_t bases[IOS_USVA_MAX];
    unsigned n, i;
    int k;

    /* key */
    printf("key %d %d %d %d %d %d %d\n", ios_usva_key_on(NULL), ios_usva_key_on(""), ios_usva_key_on("0"), ios_usva_key_on("2"),
           ios_usva_key_on("11"), ios_usva_key_on("on"), ios_usva_key_on("1"));
    /* head size */
    printf("head %u %u %u %u %u %u %u %u %u %u %u %u\n", ios_usva_head_mb(NULL), ios_usva_head_mb(""), ios_usva_head_mb("abc"), ios_usva_head_mb("8"),
           ios_usva_head_mb("16"), ios_usva_head_mb("47"), ios_usva_head_mb("64"), ios_usva_head_mb("100"), ios_usva_head_mb("128"),
           ios_usva_head_mb("129"), ios_usva_head_mb("99999999"), ios_usva_head_mb("-5"));
    /* arena gate */
    printf("arena %d %d %d %d %d %d %d\n", ios_usva_arena_ok(0x370000000ULL, 0x3f0000000ULL), ios_usva_arena_ok(0x320000000ULL, 0x420000000ULL),
           ios_usva_arena_ok(0x7027000000ULL, 0x7127000000ULL), ios_usva_arena_ok(0, 3 * GB), ios_usva_arena_ok(0, 4 * GB + 512 * MB),
           ios_usva_arena_ok(0x7c00000000ULL, 0x8000000000ULL), ios_usva_arena_ok(0x1000, 0x1000));
    /* slots */
    n = ios_usva_aligned_slots(0x320000000ULL, 0x420000000ULL, bases, IOS_USVA_MAX);
    printf("slots17 %u %llx %llx\n", n, (unsigned long long)bases[0], (unsigned long long)bases[n - 1]);
    n = ios_usva_aligned_slots(0x7027000000ULL, 0x7127000000ULL, bases, IOS_USVA_MAX);
    printf("slots454 %u %llx %llx\n", n, (unsigned long long)bases[0], (unsigned long long)bases[n - 1]);
    n = ios_usva_aligned_slots(0x320000000ULL, 0x4207fffffULL, bases, IOS_USVA_MAX);   /* an arena that ends 128 MB past a boundary: the last window does not fit */
    printf("slotsodd %u %llx\n", n, (unsigned long long)bases[n - 1]);
    n = ios_usva_aligned_slots(0x320000000ULL, 0x420000000ULL, bases, 4);
    printf("slotsmax %u\n", n);
    n = ios_usva_aligned_slots(0xfffffffff0000000ULL, 0xfffffffffffff000ULL, bases, IOS_USVA_MAX);   /* the top of the address space: no wrap-around */
    printf("slotstop %u\n", n);
    /* pick and find */
    memset(slots, 0, sizeof(slots));
    n = ios_usva_aligned_slots(0x320000000ULL, 0x420000000ULL, bases, IOS_USVA_MAX);
    for (i = 0; i < n; i++) { slots[i].base = bases[i]; slots[i].state = IOS_USVA_HELD; }
    printf("pick");
    for (k = 0; k < 18; k++)
    {
        int p = ios_usva_pick(slots, n);
        printf(" %d", p);
        if (p >= 0) slots[p].state = IOS_USVA_USED;
    }
    printf("\n");
    slots[3].state = IOS_USVA_GONE;
    slots[4].state = IOS_USVA_HELD;
    printf("pick2 %d\n", ios_usva_pick(slots, n));
    printf("find %d %d %d %d %d %d\n", ios_usva_find(slots, n, 0x410000000ULL), ios_usva_find(slots, n, 0x41fffffffULL), ios_usva_find(slots, n, 0x420000000ULL),
           ios_usva_find(slots, n, 0x40fffffffULL), ios_usva_find(slots, n, slots[4].base + 8), ios_usva_find(slots, n, slots[3].base + 8));
    /* cover */
    {
        uint64_t lo = 0x410010000ULL, hi = 0x410020000ULL;
        unsigned m = 0;

        printf("cover none %d\n", ios_usva_cover_of(lo, hi, v, 0, 0));
        m = 0; iv(v, &m, 0x410000000ULL, 0x414000000ULL, 1);
        printf("cover ours %d\n", ios_usva_cover_of(lo, hi, v, m, 0));
        m = 0; iv(v, &m, 0x410000000ULL, 0x410015000ULL, 1);
        printf("cover oursPart %d\n", ios_usva_cover_of(lo, hi, v, m, 0));
        m = 0; iv(v, &m, 0x410000000ULL, 0x410010000ULL, 1); iv(v, &m, 0x410010000ULL, 0x410030000ULL, 1);
        printf("cover oursTwoViewsWhole %d\n", ios_usva_cover_of(lo, hi, v, m, 0));
        m = 0; iv(v, &m, 0x410000000ULL, 0x410018000ULL, 1); iv(v, &m, 0x410018000ULL, 0x410020000ULL, 1);
        printf("cover oursTwo %d\n", ios_usva_cover_of(lo, hi, v, m, 0));
        m = 0; iv(v, &m, 0x40f000000ULL, 0x412000000ULL, 0);
        printf("cover foreign %d\n", ios_usva_cover_of(lo, hi, v, m, 0));
        m = 0; iv(v, &m, 0x410018000ULL, 0x412000000ULL, 0);
        printf("cover foreignPart %d\n", ios_usva_cover_of(lo, hi, v, m, 0));
        m = 0; iv(v, &m, 0x410000000ULL, 0x410018000ULL, 1); iv(v, &m, 0x410018000ULL, 0x412000000ULL, 0);
        printf("cover mixed %d\n", ios_usva_cover_of(lo, hi, v, m, 0));
        m = 0; iv(v, &m, 0x410030000ULL, 0x412000000ULL, 0); iv(v, &m, 0x400000000ULL, 0x410010000ULL, 1);   /* neighbours that only touch the range */
        printf("cover touching %d\n", ios_usva_cover_of(lo, hi, v, m, 0));
        m = 0; iv(v, &m, 0x410000000ULL, 0x414000000ULL, 1);
        printf("cover overflow %d\n", ios_usva_cover_of(lo, hi, v, m, 1));
    }
    /* decisions: x_off, len, hw, cover */
    printf("class");
    printf(" %d", ios_usva_commit_class(0, 16 * MB, 0, IOS_USVA_COVER_OURS));
    printf(" %d", ios_usva_commit_class(64 * MB, 16 * MB, 64 * MB, IOS_USVA_COVER_NONE));
    printf(" %d", ios_usva_commit_class(60 * MB, 16 * MB, 60 * MB, IOS_USVA_COVER_OURS_PART));
    printf(" %d", ios_usva_commit_class(64 * MB, 16 * MB, 64 * MB, IOS_USVA_COVER_FOREIGN_PART));
    printf(" %d", ios_usva_commit_class(64 * MB, 16 * MB, 64 * MB, IOS_USVA_COVER_FOREIGN));
    printf(" %d", ios_usva_commit_class(96 * MB, 16 * MB, 64 * MB, IOS_USVA_COVER_FOREIGN));
    printf(" %d", ios_usva_commit_class(250 * MB, 16 * MB, 64 * MB, IOS_USVA_COVER_NONE));
    printf(" %d", ios_usva_commit_class(0, 0, 0, IOS_USVA_COVER_NONE));
    printf(" %d", ios_usva_commit_class(0xfffffffffffff000ULL, 0x2000, 0, IOS_USVA_COVER_NONE));
    printf(" %d", ios_usva_commit_class(255 * MB, 1 * MB, 0, IOS_USVA_COVER_NONE));
    printf(" %d", ios_usva_commit_class(255 * MB + 4096, 1 * MB, 0, IOS_USVA_COVER_NONE));
    printf(" %d", ios_usva_commit_class(0, 4096, 0, 99));
    printf("\n");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as tmp:
        c = os.path.join(tmp, "t.c")
        exe = os.path.join(tmp, "t")
        open(c, "w").write(harness)
        b = subprocess.run([cc, "-std=gnu99", "-Wall", "-Wextra", "-Werror", "-I", str(hdr_path.parent), "-o", exe, c], capture_output=True, text=True)
        check("ios_unity_va.h builds on the host (-Wall -Wextra -Werror)", b.returncode == 0, b.stderr[-1500:])
        if b.returncode == 0:
            out = subprocess.run([exe], capture_output=True, text=True).stdout.splitlines()
            got = {l.split(" ", 1)[0] + (" " + l.split(" ")[1] if l.startswith("cover") else ""): l for l in out}
            line = lambda key: next((l for l in out if l.startswith(key)), "")
            check("the key: only exactly 1", line("key ") == "key 0 0 0 0 0 0 1", line("key "))
            check("the head: default 64, clamped to 16..128, rounded down to a multiple of 16, junk and overflow give 64",
                  line("head ") == "head 64 64 64 16 16 32 64 96 128 128 64 64", line("head "))
            check("the arena gate: 3 to 4.5 GB only (a 2 GB arena, an 8 or 16 GB arena and an empty one are left alone)",
                  line("arena ") == "arena 0 1 1 1 1 0 0", line("arena "))
            check("a 4 GB arena at 0x320000000 has 16 aligned windows, 0x320000000 to 0x410000000",
                  line("slots17 ") == "slots17 16 320000000 410000000", line("slots17 "))
            check("a 4 GB arena at 0x7027000000 (454 GB map) has 15, the first at 0x7030000000, the last at 0x7110000000",
                  line("slots454 ") == "slots454 15 7030000000 7110000000", line("slots454 "))
            check("a window that would end past the arena is no slot", line("slotsodd ") == "slotsodd 16 410000000", line("slotsodd "))
            check("the slot table is bounded and does not wrap at the top of the address space",
                  line("slotsmax ") == "slotsmax 4" and line("slotstop ") == "slotstop 0", line("slotstop "))
            check("a piece gets the highest held head; the 17th request finds none",
                  line("pick ") == "pick 15 14 13 12 11 10 9 8 7 6 5 4 3 2 1 0 -1 -1", line("pick "))
            check("a gone slot is never given out again, a held one below is", line("pick2 ") == "pick2 4", line("pick2 "))
            check("a window belongs to its address only while in use, from its base to 256 MB below the next one",
                  line("find ") == "find 15 15 -1 14 -1 -1", line("find "))
            check("cover: none / ours whole / ours part / ours whole in the second of two views / ours in two views / foreign whole / foreign part / mixed / touching only / more views than collected",
                  [line("cover none"), line("cover ours "), line("cover oursPart"), line("cover oursTwoViewsWhole"), line("cover oursTwo "), line("cover foreign "),
                   line("cover foreignPart"), line("cover mixed"), line("cover touching"), line("cover overflow")] ==
                  ["cover none 0", "cover ours 1", "cover oursPart 2", "cover oursTwoViewsWhole 1", "cover oursTwo 2", "cover foreign 3", "cover foreignPart 4",
                   "cover mixed 4", "cover touching 0", "cover overflow 4"], [l for l in out if l.startswith("cover")])
            check("decisions: pass, grow, straddle, conflict, refuse at the growth point, ambiguous elsewhere, outside, empty, wrap, the window's last page(s), a bad cover",
                  line("class ") == "class 0 1 2 3 4 5 6 6 6 0 6 6" or line("class ") == "class 0 1 2 3 4 5 6 6 6 1 6 6", line("class "))

print("PASS: Unity windows" if ok else "FAIL: Unity windows")
sys.exit(0 if ok else 1)
