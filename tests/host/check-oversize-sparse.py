#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""bcd.cfg oversize-reserve-sparse = 1: sparse oversized reserves (build/ntdll-unix/ios_oversize_sparse.h, the glue in virtual_ios.c).

A UE5 Shipping game reserves one unhinted 48 GiB block and commits each of its binned allocator's pools at base + k GiB. oversize-reserve = 1
served it with 15 GiB real at its start, so the first commit of pool 15 failed (c0000019) and the game waited with no window. With the key, the
block gets a real head at every stride (1024 MB, 256 MB heads, halved down to 16 MB where the whole head is not free) and a view for every
commit where the address space is free.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

R = Path(__file__).resolve().parents[2]
hdr_path = R / "build/ntdll-unix/ios_oversize_sparse.h"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("  " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


harness = r'''
#include <stdio.h>
#include <stdint.h>
#include "ios_oversize_sparse.h"

#define GiB (1ULL << 30)
#define MiB (1ULL << 20)

struct model { unsigned n; uint64_t lo[16], hi[16]; };

static int model_free( void *ctx, uint64_t lo, uint64_t len )
{
    struct model *m = ctx;
    unsigned i;
    for (i = 0; i < m->n; i++) if (m->lo[i] < lo + len && m->hi[i] > lo) return 0;
    return 1;
}

static void add( struct model *m, uint64_t lo, uint64_t hi ) { m->lo[m->n] = lo; m->hi[m->n++] = hi; }

int main( void )
{
    uint64_t lo = 0, hi = 0, b, gb = 0, ge = 0, f, end = 0x8000000000ULL, band = 0x7000000000ULL, full = 0xc00000000ULL;
    unsigned s, w;
    int r;
    struct model m = { 0 };

    printf( "mb %llu %llu %llu %llu\n", (unsigned long long)(ios_osp_mb( 0, 256, 16, 16384 ) >> 20),
            (unsigned long long)(ios_osp_mb( 8, 256, 16, 16384 ) >> 20), (unsigned long long)(ios_osp_mb( 99999, 256, 16, 16384 ) >> 20),
            (unsigned long long)(ios_osp_mb( 1024, 1024, 64, 65536 ) >> 20) );
    printf( "count %u %u %u %u\n", ios_osp_head_count( full, GiB ), ios_osp_head_count( full + 1, GiB ), ios_osp_head_count( 0, GiB ),
            ios_osp_head_count( 1024 * GiB, GiB ) );
    r = ios_osp_head_range( 0x7400000000ULL, full, GiB, 256 * MiB, 0, end, &lo, &hi );
    printf( "head0 %d %llx %llx\n", r, (unsigned long long)lo, (unsigned long long)hi );
    r = ios_osp_head_range( 0x7400000000ULL, full, GiB, 256 * MiB, 47, end, &lo, &hi );
    printf( "head47 %d %llx %llx\n", r, (unsigned long long)lo, (unsigned long long)hi );
    r = ios_osp_head_range( 0x7400000000ULL, full, GiB, 256 * MiB, 48, end, &lo, &hi );
    printf( "head48 %d\n", r );
    r = ios_osp_head_range( 0x7440000000ULL, full, GiB, 256 * MiB, 47, end, &lo, &hi );   /* starts at the map's end */
    printf( "headpast %d\n", r );
    r = ios_osp_head_range( 0x7430000000ULL, full, GiB, 256 * MiB, 47, end, &lo, &hi );   /* 0x7ff0000000 + 256 MB runs past it */
    printf( "headclip %d %llx\n", r, (unsigned long long)hi );

    /* the iOS 27 band of the first device run: JIT pool alias and Wine's furniture, the images and TEBs under 0x7200000000, the arena's first 2 GB */
    add( &m, 0x7000000000ULL, 0x7040000000ULL );
    add( &m, 0x71f37c0000ULL, 0x7200000000ULL );
    add( &m, 0x7c00000000ULL, 0x7c80000000ULL );
    /* with the 16 GB arena at 0x7c00000000 the whole reserve must lie below it: only 0x7000000000 is left, and its first head is the furniture */
    b = ios_osp_pick_base( band, 0x7c00000000ULL, full, GiB, 256 * MiB, 16 * MiB, model_free, &m, &s, &w );
    printf( "arena16 %llx %u %u\n", (unsigned long long)b, s, w );
    /* head 32 of a base at 0x73fc000000 starts 64 MB under the arena's fill: halved to 64 MB */
    f = ios_osp_head_fit( 0x73fc000000ULL, full, GiB, 256 * MiB, 16 * MiB, 32, end, model_free, &m, &lo, &hi );
    printf( "fit %llx %llx %llx\n", (unsigned long long)f, (unsigned long long)lo, (unsigned long long)hi );
    f = ios_osp_head_fit( 0x7400000000ULL, full, GiB, 256 * MiB, 16 * MiB, 32, end, model_free, &m, &lo, &hi );
    printf( "nofit %llx\n", (unsigned long long)f );

    /* the key's layout: the arena is the top 8 GB, so the band ends at 0x7e00000000; the furniture, the emulator's return sentinel page at
     * 0x70ffff0000 and the 64-bit images and TEBs in [0x71e0000000, 0x7200000000) */
    m.n = 0;
    add( &m, 0x7000000000ULL, 0x7040000000ULL );
    add( &m, 0x70ffff0000ULL, 0x70ffff4000ULL );
    add( &m, 0x71e0000000ULL, 0x7200000000ULL );
    b = ios_osp_pick_base( band, 0x7e00000000ULL, full, GiB, 256 * MiB, 16 * MiB, model_free, &m, &s, &w );
    printf( "arena8 %llx %u %u %d\n", (unsigned long long)b, s, w, b + full <= 0x7e00000000ULL );

    /* a 32-bit window (4 GB and its guard page) still held at 0x7200000000: it costs any lattice 4 strides */
    add( &m, 0x7200000000ULL, 0x7300004000ULL );
    b = ios_osp_pick_base( band, 0x7e00000000ULL, full, GiB, 256 * MiB, 16 * MiB, model_free, &m, &s, &w );
    printf( "wow %llx %u %u %d\n", (unsigned long long)b, s, w, model_free( &m, b, 16 * MiB ) );

    /* nothing free at all */
    m.n = 0;
    add( &m, band, end );
    b = ios_osp_pick_base( band, end, full, GiB, 256 * MiB, 16 * MiB, model_free, &m, &s, &w );
    printf( "none %llx %u\n", (unsigned long long)b, s );
    b = ios_osp_pick_base( band, end, 80 * GiB, GiB, 256 * MiB, 16 * MiB, model_free, &m, &s, &w );
    printf( "toobig %llx\n", (unsigned long long)b );
    printf( "foreign %d %d %d %d %d %d\n", ios_osp_refuse_foreign( 0, 0, 1 ), ios_osp_refuse_foreign( 0x100000, 0x200000, 1 ),
            ios_osp_refuse_foreign( 0x200000, 0x200000, 1 ), ios_osp_refuse_foreign( 0x100000, 0, 0 ), ios_osp_refuse_foreign( 0x100000, 0x10000, 0 ),
            ios_osp_refuse_foreign( 0, 0, 0 ) );

    /* growth: a commit of 64 KB at pool 15 of a reserve at 0x73f0000000, nothing around it */
    b = 0x73f0000000ULL;
    r = ios_osp_grow_range( b + 15 * GiB, b + 15 * GiB + 0x10000, 0, b + full, b, b + full, end, 32 * MiB, &gb, &ge );
    printf( "grow %d %llx %llx\n", r, (unsigned long long)gb, (unsigned long long)ge );
    /* the head below ends at the commit and a view of the program lies 8 MB above it: the view is held between them */
    r = ios_osp_grow_range( b + 15 * GiB + 256 * MiB, b + 15 * GiB + 256 * MiB + 0x4000, b + 15 * GiB + 256 * MiB, b + 15 * GiB + 264 * MiB,
                            b, b + full, end, 32 * MiB, &gb, &ge );
    printf( "between %d %llx %llx\n", r, (unsigned long long)gb, (unsigned long long)ge );
    /* a commit in the middle of a 64 KB block whose start a foreign view holds: refused */
    r = ios_osp_grow_range( b + 0x14000, b + 0x18000, b + 0x13000, b + full, b, b + full, end, 32 * MiB, &gb, &ge );
    printf( "block %d\n", r );
    /* the map's end bounds it */
    r = ios_osp_grow_range( end - 0x20000, end - 0x10000, 0, 0x8100000000ULL, 0x7400000000ULL, 0x8100000000ULL, end, 32 * MiB, &gb, &ge );
    printf( "mapend %d %llx\n", r, (unsigned long long)ge );
    r = ios_osp_grow_range( end, end + 0x10000, 0, 0x8100000000ULL, 0x7400000000ULL, 0x8100000000ULL, end, 32 * MiB, &gb, &ge );
    printf( "pastend %d\n", r );
    r = ios_osp_grow_range( b, b, 0, b + full, b, b + full, end, 32 * MiB, &gb, &ge );
    printf( "empty %d\n", r );
    return 0;
}
'''

cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    print("SKIP host run: no C compiler")
else:
    with tempfile.TemporaryDirectory() as d:
        c = Path(d) / "osp.c"
        exe = Path(d) / ("osp.exe" if os.name == "nt" else "osp")
        c.write_text(harness)
        r = subprocess.run([cc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", str(hdr_path.parent), "-o", str(exe), str(c)],
                           capture_output=True, text=True)
        check("ios_oversize_sparse.h compiles on the host with -Wall -Wextra -Werror", r.returncode == 0, r.stderr[-800:])
        if r.returncode == 0:
            out = {}
            for line in subprocess.run([str(exe)], capture_output=True, text=True).stdout.splitlines():
                k, _, v = line.partition(" ")
                out[k] = v.strip()
            check("sizes: 0 is the default, a value under or over the range is clamped", out.get("mb") == "256 16 16384 1024", out.get("mb"))
            check("48 GiB at 1 GiB is 48 heads, one byte more 49; nothing and 1024 heads are not served", out.get("count") == "48 49 0 0", out.get("count"))
            check("head 0 of a reserve at 0x7400000000 is its first 256 MB", out.get("head0") == "1 7400000000 7410000000", out.get("head0"))
            check("head 47 is the stride's first 256 MB 47 GiB up", out.get("head47") == "1 7fc0000000 7fd0000000", out.get("head47"))
            check("there is no head 48", out.get("head48") == "0", out.get("head48"))
            check("a head that starts at the map's end is none", out.get("headpast") == "0", out.get("headpast"))
            check("a head that runs past the map's end is clipped to it", out.get("headclip") == "1 8000000000", out.get("headclip"))
            check("with the 16 GB arena the whole reserve must lie below 0x7c00000000: no base (its only one, 0x7000000000, is the furniture)",
                  out.get("arena16") == "0 0 0", out.get("arena16"))
            check("a head that is not free whole is halved: 64 MB under the arena's fill", out.get("fit") == "4000000 7bfc000000 7c00000000", out.get("fit"))
            check("a head whose start is taken is not held at any size", out.get("nofit") == "0", out.get("nofit"))
            check("with the key's 8 GB arena: base 0x7200000000, 48 of 48 heads at their full size, the whole reserve below 0x7e00000000",
                  out.get("arena8") == "7200000000 48 48 1", out.get("arena8"))
            wow = out.get("wow", "").split()
            check("a 32-bit window still held: it costs the lattice 4 strides (44 of 48), and the base picked has its first head free",
                  len(wow) == 4 and wow[1] == "44" and wow[3] == "1", out.get("wow"))
            check("no free first head anywhere: no base", out.get("none") == "0 0", out.get("none"))
            check("a reserve whose heads cannot fit the band: no base", out.get("toobig") == "0", out.get("toobig"))
            check("inside a foreign view: only the stride's next step is refused (a headless stride's first commit at its start too); the "
                  "emulator's commits elsewhere in a headless stride pass",
                  out.get("foreign") == "1 0 1 0 0 1", out.get("foreign"))
            check("a 64 KB commit at pool 15 gets the 32 MB around it", out.get("grow") == "1 77b0000000 77b2000000", out.get("grow"))
            check("between the head below and a view 8 MB above, the view is [head end, that view)",
                  out.get("between") == "1 77c0000000 77c0800000", out.get("between"))
            check("a commit whose 64 KB block starts in a foreign view is refused", out.get("block") == "0", out.get("block"))
            check("the map's end bounds a grown view", out.get("mapend") == "1 8000000000", out.get("mapend"))
            check("a commit at or past the map's end is refused", out.get("pastend") == "0", out.get("pastend"))
            check("an empty range is refused", out.get("empty") == "0", out.get("empty"))

print("check-oversize-sparse: " + ("ok" if ok else "FAILED"))
raise SystemExit(0 if ok else 1)
