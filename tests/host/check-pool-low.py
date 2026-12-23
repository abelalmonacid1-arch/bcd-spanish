#!/usr/bin/env python3
"""Region C for FEX's code buffers (pool-low = 1) in virtual_ios.c; no Wine runs.

GTA V Enhanced, iPhone 17 Pro Max (build 374, 2026-10-04 09:25): the pool is 560 MB
below the main thread's stack + 304 MB above it, the 240 MB big-image slot holds
libcef.dll, and the head ran dry at 557 of the 560 MB below the hole while every
process's 16 MB code buffer had gone to the tail. Every log also shows a 416-476 MB
free run below the 0x140000000 executable window. With pool-low the app takes that
run (less a 128 MB margin) as a third debugger region, region C, outside the pool
span, and maps its RW alias at the pool's RX->RW distance in one reservation;
WINE_IOS_JIT_TAIL_REGION names it and ntdll carves FEX's code buffers from it first.

Compiles the production helpers from build/ntdll-unix/virtual_ios.c
(ios_jit_low_contains, ios_jit_low_rw_contains, ios_jit_low_overlaps,
ios_pool_low_parse, ios_pool_low_take, ios_pool_alias_extent, ios_sc_layout_pick and
the split-pool helpers) with AddressSanitizer/UBSan and checks:
  - without WINE_IOS_JIT_TAIL_REGION nothing is in region C and the predicates are 0;
  - the env parser takes only a page-aligned region of 16 MB or more entirely below
    the pool span, whose alias at the pool's distance does not wrap;
  - a C carve recorded with the wrapping offset (rx_C - rx) gives back its RX address
    as rx + off and its RW alias as rw + off, which is what every rx/rw + off path
    (reuse, free, lookup, census, the Mach store and backpatch emulation) relies on;
  - C's bump never hands out a byte past C and consumes nothing on a refusal;
  - Social Club layout 2: with C the alias reservation starts at 0x7900000000 and
    still ends below the V8 cage, so the layout stays 2; with the pool's own RW base
    alone it would fall back to layout 1;
  - a build-374-shaped model: without C the tail carves eat the pool's head room and
    the head fails; with C every carve lands in C, the head gets the whole span, and
    WoW64 carves still go to the tail.
"""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
native = (root / 'build/ntdll-unix/virtual_ios.c').read_text()


def function(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2] + '\n'


# --- compiled helpers -----------------------------------------------------------
low_block = native[native.index('uintptr_t ios_jit_low_rx_global, ios_jit_low_rw_global;'):]
low_block = low_block[:low_block.index('\n}', low_block.index('static void ios_pool_alias_extent(')) + 2] + '\n'
split_helpers = ''.join(function(native, sig) for sig in (
    'static size_t ios_pool_hole_head_place(',
    'static size_t ios_pool_hole_tail_start(',
    'static void ios_pool_tail_unreserve(',
))
sc_defs = ''.join(m.group(0) + '\n' for m in re.finditer(r'^#define IOS_SC2_(RW_ALIAS|RW_MAX|CAGE_BASE|E_BASE|POOL_REAL)\s+\S+',
                                                       native, re.M))
pick = function(native, 'static int ios_sc_layout_pick(')
carve_in_low = function(native, 'static int ios_tail_carve_in_low(')

harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#define FAIL(...) do { fprintf(stderr, __VA_ARGS__); exit(1); } while (0)
#define MB ((size_t)1 << 20)
static void *ios_jit_rx_base_global;
''' + low_block + split_helpers + sc_defs + pick + carve_in_low + r'''

static void set_low( uintptr_t rx, uintptr_t rw, size_t size )
{
    ios_jit_low_rx_global = rx; ios_jit_low_rw_global = rw; ios_jit_low_size_global = size; ios_jit_low_reserved = 0;
}

/* --- the pool model of check-pool-split.py, with region C in front of the tail --- */
struct range { uint64_t lo, size; };
static struct range live[4096];
static int nlive;
static size_t total, head, tail_resv, hole_off, hole_end;
static uint64_t pool_rx;

static void check_new( uint64_t lo, uint64_t size, const char *what )
{
    int i;
    if (lo >= pool_rx && lo - pool_rx < total && hole_end > hole_off &&
        lo - pool_rx < hole_end && lo - pool_rx + size > hole_off) FAIL("%s in the hole\n", what);
    for (i = 0; i < nlive; i++)
        if (lo < live[i].lo + live[i].size && lo + size > live[i].lo)
            FAIL("%s 0x%llx+0x%llx overlaps 0x%llx+0x%llx\n", what, (unsigned long long)lo, (unsigned long long)size,
                 (unsigned long long)live[i].lo, (unsigned long long)live[i].size);
    live[nlive].lo = lo; live[nlive].size = size; nlive++;
}

static int head_alloc( size_t size )
{
    size_t cand = ios_pool_hole_head_place( head, size, hole_off, hole_end );
    if (cand + size > total - tail_resv) return 0;
    check_new( pool_rx + cand, size, "head" );
    head = cand + size;
    return 1;
}

static unsigned low_carves, tail_carves;
/* NtAllocateVirtualMemoryEx's EC_CODE order: region C first (not for WoW64), then the tail */
static int code_alloc( size_t size, int wow )
{
    size_t loff, cur = tail_resv, start, off;
    int low_ok = ios_jit_low_size_global && !wow;
    if (low_ok && size <= IOS_POOL_LOW_CARVE_MAX &&
        ios_pool_low_take( &ios_jit_low_reserved, ios_jit_low_size_global, size, &loff ))
    {
        uint64_t rx = ios_jit_low_rx_global + loff;
        size_t rec = (size_t)(rx - (uint64_t)(uintptr_t)ios_jit_rx_base_global);   /* the recorded `off` */
        if (!ios_tail_carve_in_low( rec )) FAIL("C carve not recognised by its offset\n");
        if ((uint64_t)(uintptr_t)ios_jit_rx_base_global + rec != rx) FAIL("rx + off is not the carve\n");
        if (!ios_jit_low_contains( rx ) || !ios_jit_low_contains( rx + size - 1 ) ||
            (loff + size == ios_jit_low_size_global && ios_jit_low_contains( rx + size ))) FAIL("C carve bounds\n");
        check_new( rx, size, "C carve" );
        low_carves++;
        return 1;
    }
    start = hole_end > hole_off ? ios_pool_hole_tail_start( total, cur, size, hole_off, hole_end ) : cur;
    off = total - start - size;
    if (start + size > (total / 4) * 3 || off < head) return 0;
    tail_resv = start + size;
    if (ios_tail_carve_in_low( off )) FAIL("a tail carve taken for a C carve\n");
    check_new( pool_rx + off, size, "tail carve" );
    tail_carves++;
    return 1;
}

/* build 374: A 560 MB, the stack hole, B 304 MB of which 240 MB are the big-image slot
 * (modelled as part of the hole for everything else); 7 processes x 16 MB of FEX code,
 * images in 5 MB steps. Returns the MB of images the head took. */
static size_t gta374( int with_low, int wow_every )
{
    size_t a = 560 * MB, b = a + 10 * MB, i, got = 0;
    pool_rx = 0x148000000ull; total = b + 304 * MB; head = 0; tail_resv = 0; nlive = 0;
    hole_off = a; hole_end = b + 240 * MB;                  /* ios_jit_hole_end_eff */
    ios_jit_rx_base_global = (void *)(uintptr_t)pool_rx;
    if (with_low) set_low( 0x12e000000ull, 0x7025000000ull - (pool_rx - 0x12e000000ull), 288 * MB );
    else set_low( 0, 0, 0 );
    low_carves = tail_carves = 0;
    for (i = 0; i < 7; i++)
    {
        if (!code_alloc( 16 * MB, wow_every && (i % wow_every) == 0 )) FAIL("code buffer %zu refused\n", i);
        while (head_alloc( 5 * MB )) { got += 5; if (got >= 70 * (i + 1)) break; }
    }
    while (head_alloc( 5 * MB )) got += 5;
    return got;
}

int main( void )
{
    uint64_t rx = 0x148000000ull, rw = 0x7025000000ull, size = 0x36000000ull, lrx, lsz, lo, span;
    size_t off;
    volatile size_t res = 0;

    /* off: nothing is region C */
    set_low( 0, 0, 0 );
    if (ios_jit_low_contains( 0 ) || ios_jit_low_contains( 0x12e000000ull ) || ios_jit_low_rw_contains( 0 ) ||
        ios_jit_low_overlaps( 0, ~(uintptr_t)0 >> 1 )) FAIL("pool-low off still sees a region C\n");
    printf("PASS: without WINE_IOS_JIT_TAIL_REGION nothing is region C\n");

    /* the env parser */
    if (!ios_pool_low_parse( "12e000000:12000000", rx, rw, size, &lrx, &lsz ) || lrx != 0x12e000000ull || lsz != 0x12000000ull)
        FAIL("a good region refused\n");
    if (!ios_pool_low_parse( "12c800000:13800000", rx, rw, size, &lrx, &lsz ) ||
        lrx != 0x12c800000ull || lsz != 312 * MB || lrx + lsz != 0x140000000ull)
        FAIL("page-fitted 312MB C refused\n");
    if (ios_pool_low_parse( "12e000000:12000000", 0, rw, size, &lrx, &lsz )) FAIL("no pool\n");
    if (ios_pool_low_parse( "12e002000:12000000", rx, rw, size, &lrx, &lsz )) FAIL("unaligned base\n");
    if (ios_pool_low_parse( "12e000000:ff0000", rx, rw, size, &lrx, &lsz )) FAIL("under 16 MB\n");
    if (ios_pool_low_parse( "13e000000:12000000", rx, rw, size, &lrx, &lsz )) FAIL("reaches into the pool\n");
    if (ios_pool_low_parse( "150000000:4000000", rx, rw, size, &lrx, &lsz )) FAIL("inside the pool span\n");
    if (ios_pool_low_parse( "12e000000", rx, rw, size, &lrx, &lsz )) FAIL("no size\n");
    if (ios_pool_low_parse( "", rx, rw, size, &lrx, &lsz )) FAIL("empty\n");
    if (ios_pool_low_parse( "0:12000000", rx, rw, size, &lrx, &lsz )) FAIL("zero base\n");
    if (ios_pool_low_parse( "12e000000:12000000", rx, 0x10000000ull, size, &lrx, &lsz )) FAIL("alias would wrap\n");
    if (!ios_pool_low_parse( "136000000:12000000", rx, rw, size, &lrx, &lsz )) FAIL("ending right at the pool\n");
    printf("PASS: WINE_IOS_JIT_TAIL_REGION is taken only page-aligned, >= 16 MB, below the pool span\n");

    /* the same distance: rx + off / rw + off for a C carve recorded with a wrapping offset */
    ios_jit_rx_base_global = (void *)(uintptr_t)rx;
    set_low( 0x12e000000ull, rw - (rx - 0x12e000000ull), 0x12000000 );
    off = (size_t)(0x12f000000ull - rx);
    if ((uint64_t)(uintptr_t)ios_jit_rx_base_global + off != 0x12f000000ull) FAIL("rx + off\n");
    if (rw + off != ios_jit_low_rw_global + 0x1000000) FAIL("rw + off is not C's alias\n");
    if (!ios_tail_carve_in_low( off ) || ios_tail_carve_in_low( 0 ) || ios_tail_carve_in_low( size - 0x4000 ))
        FAIL("ios_tail_carve_in_low\n");
    if (!ios_jit_low_contains( 0x12e000000ull ) || !ios_jit_low_contains( 0x13fffffffull ) ||
        ios_jit_low_contains( 0x140000000ull ) || ios_jit_low_contains( 0x12dffffffull )) FAIL("RX bounds\n");
    if (!ios_jit_low_rw_contains( ios_jit_low_rw_global ) || ios_jit_low_rw_contains( rw ) ||
        ios_jit_low_rw_contains( ios_jit_low_rw_global - 1 )) FAIL("RW bounds\n");
    if (ios_jit_low_overlaps( 0x12d000000ull, 0x1000000 ) || ios_jit_low_overlaps( 0x12d000000ull, 0x1000001 ) != 1 ||
        ios_jit_low_overlaps( ios_jit_low_rw_global + 0x11fff000, 0x10000 ) != 2 || ios_jit_low_overlaps( 0x12e000000ull, 0 ))
        FAIL("overlap\n");
    printf("PASS: a C carve's wrapping offset gives rx + off = its RX address and rw + off = its RW alias\n");

    /* C's bump */
    if (!ios_pool_low_take( &res, 64 * MB, 16 * MB, &off ) || off != 0 || res != 16 * MB) FAIL("first take\n");
    if (!ios_pool_low_take( &res, 64 * MB, 48 * MB, &off ) || off != 16 * MB || res != 64 * MB) FAIL("exact fill\n");
    if (ios_pool_low_take( &res, 64 * MB, 0x4000, &off ) || res != 64 * MB) FAIL("past the end, or consumed on refusal\n");
    res = 0;
    if (ios_pool_low_take( &res, 64 * MB, 128 * MB, &off ) || res != 0) FAIL("larger than C\n");
    printf("PASS: region C's bump never passes its end and consumes nothing when it refuses\n");

    /* Social Club layout 2: C's alias at 0x7900000000, the pool's above it */
    {
        uint64_t prx = 0x14a000000ull, psz = 0x36000000ull, crx = 0x12e000000ull, csz = 0x12000000ull;
        uint64_t prw = IOS_SC2_RW_ALIAS + (prx - crx);
        ios_pool_alias_extent( prx, prw, psz, crx, csz, &lo, &span );
        if (lo != IOS_SC2_RW_ALIAS || span != psz + (prx - crx)) FAIL("alias extent\n");
        if (ios_sc_layout_pick( "2", lo, span ) != 2) FAIL("layout 2 lost with region C\n");
        if (ios_sc_layout_pick( "2", prw, psz ) != 1) FAIL("the pool's base alone should not pass for layout 2\n");
        if (lo + span > IOS_SC2_CAGE_BASE || lo < IOS_SC2_E_BASE + IOS_SC2_POOL_REAL) FAIL("the reservation hits a hold\n");
        ios_pool_alias_extent( prx, IOS_SC2_RW_ALIAS, psz, 0, 0, &lo, &span );
        if (lo != IOS_SC2_RW_ALIAS || span != psz || ios_sc_layout_pick( "2", lo, span ) != 2) FAIL("layout 2 without C\n");
        /* the whole band below the window plus the full band above it still fits the 4 GB */
        ios_pool_alias_extent( 0x148000000ull, IOS_SC2_RW_ALIAS + (0x148000000ull - 0x119000000ull), 0x38000000ull,
                               0x119000000ull, 0x27000000ull, &lo, &span );
        if (span > IOS_SC2_RW_MAX || ios_sc_layout_pick( "2", lo, span ) != 2) FAIL("worst case span\n");
    }
    printf("PASS: layout 2 keeps 0x%llx with region C in front of the pool's alias, ending below the V8 cage\n",
           (unsigned long long)IOS_SC2_RW_ALIAS);

    /* build 374 */
    {
        size_t without = gta374( 0, 0 ), with = gta374( 1, 0 ), lc = low_carves, tc = tail_carves, wow;
        if (lc != 7 || tc != 0) FAIL("with C: %u C carves, %u tail carves\n", low_carves, tail_carves);
        if (with < without + 7 * 16 - 16) FAIL("head %zu MB with C vs %zu MB without\n", with, without);
        wow = gta374( 1, 2 );
        if (low_carves != 3 || tail_carves != 4) FAIL("WoW64 carves went to C (%u C, %u tail)\n", low_carves, tail_carves);
        printf("PASS: build 374 shape: head %zu MB without region C, %zu MB with it (%zu C carves, %zu tail); "
               "WoW64 carves stay in the tail (head %zu MB)\n", without, with, lc, tc, wow);
    }
    return 0;
}
'''

with tempfile.TemporaryDirectory() as t:
    c = Path(t) / 'low.c'
    c.write_text(harness)
    exe = Path(t) / 'low'
    subprocess.run(['cc', '-std=gnu11', '-O1', '-Wall', '-Wno-unused-function', '-Wno-unused-variable',
                    '-fsanitize=address,undefined', '-fno-sanitize-recover=all', str(c), '-o', str(exe)], check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True)
    print(out.stdout, end='')
    assert out.returncode == 0, out.stdout + out.stderr
