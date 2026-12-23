#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[ill-guest]: the guest bytes FEX could not decode (ios_ill_guest_diag.h); no Wine runs.

Jetboard Joust (a tester's iPad16,3, build 592, seven Send Logs of 2026-10-23) gets through the .NET runtime's compare-and-swap on its RWX code
pages and ends 2 s later in "Invalid instruction in entry block: 7193D880E0" -> SIGILL in the dispatcher -> the runtime's own FailFast (c000001d).
The logs never say what is AT that address; the ILL report prints the dispatcher's registers and the L1 entry only. The report added here prints
64 bytes of the guest's view of the block and, for an anonymous RWX alias of the JIT pool, the same bytes through the alias pointer.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
header = (root / 'build/ntdll-unix/ios_ill_guest_diag.h').read_text()
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + detail) if (detail and not cond) else ''))
    ok = ok and bool(cond)


# ---------------------------------------------------------------- compiled runs
cc = os.environ.get('CC', 'cc')
# The guest window of the compiled runs (GB). arm64 macOS reserves 0x1000000000-0x7000000000 in every process (the M5 Max,
# build 672), so there it sits at 0x16000000000; on the Intel host it stays at 0x6000000000. The alias view is GB + 4 GB.
GB = 0x16000000000 if os.uname().machine == 'arm64' else 0x6000000000
PRELUDE = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>

#define arm_thread_state64_t fake_arm_thread_state64_t
typedef struct { uint64_t __x[29]; uint64_t __fp, __lr, __sp, __pc; } fake_arm_thread_state64_t;
#undef __darwin_arm_thread_state64_get_pc
#define __darwin_arm_thread_state64_get_pc(ts) ((ts).__pc)
unsigned long long ios_jit_module_base_for_va( unsigned long long va, unsigned long long *size_out ) { (void)va; (void)size_out; return 0; }
static const char *ios_pe_module_name( uint64_t base ) { (void)base; return "?"; }
void *ios_jit_rx_base_global;
size_t ios_jit_pool_size_global;
int ios_jit_low_contains( uintptr_t a ) { (void)a; return 0; }

/* the alias table of the test: [guest_lo, guest_lo + 0x4000) -> alias_lo */
static uintptr_t g_guest_lo, g_alias_lo;
uintptr_t ios_jit_anon_alias_lookup(uintptr_t a)
{
    return g_guest_lo && a >= g_guest_lo && a < g_guest_lo + 0x4000 ? g_alias_lo + (a - g_guest_lo) : 0;
}
'''

MAIN = r'''
static uint8_t *page(uint64_t at, size_t n)
{
    /* Host page by host page (M5 Max, build 672: 16 KB pages there, 4 KB on the Intel VM): the window's pieces sit at
       4 KB offsets, so two may share a host page; a page an earlier piece already mapped is fine. */
    const uint64_t pg = vm_page_size, lo = at & ~(pg - 1), hi = (at + n + pg - 1) & ~(pg - 1);
    for (uint64_t p = lo; p < hi; p += pg)
    {
        mach_vm_address_t m = p;
        kern_return_t k = mach_vm_allocate(mach_task_self(), &m, pg, VM_FLAGS_FIXED);
        if (k == KERN_NO_SPACE)
        {   /* taken as already there only when it is a read-write page (one an earlier piece of this program mapped) */
            mach_vm_address_t q = p; mach_vm_size_t qs = 0; vm_region_basic_info_data_64_t ri;
            mach_msg_type_number_t rc = VM_REGION_BASIC_INFO_COUNT_64; mach_port_t ro;
            if (mach_vm_region(mach_task_self(), &q, &qs, VM_REGION_BASIC_INFO_64, (vm_region_info_t)&ri, &rc, &ro) == KERN_SUCCESS
                && q <= p && (ri.protection & 3) == 3) continue;
        }
        if (k != KERN_SUCCESS) { puts("alloc-failed"); exit(3); }
    }
    return (uint8_t *)(uintptr_t)at;
}

int main(int argc, char **argv)
{
    const char *s = argc > 1 ? argv[1] : "";
    uint8_t *g = page(GB, 0x8000), *a = page((GB + 0x100000000ULL), 0x8000);
    /* the guest view: the block's address 0x6000001e0 sits 0x1e0 into the first page; bytes ramp 0,1,2,... so every row is checkable */
    for (unsigned i = 0; i < 0x4000; i++) { g[i] = (uint8_t)i; a[i] = (uint8_t)i; }
    g_guest_lo = GB; g_alias_lo = (GB + 0x100000000ULL);
    if (!strcmp(s, "plain")) {
        g_guest_lo = 0;                                                      /* no alias covers it */
        ios_ill_guest_bytes((GB + 0x1e0ULL), 0x169ff84e8ULL);
    } else if (!strcmp(s, "same")) {
        ios_ill_guest_bytes((GB + 0x1e0ULL), 0x169ff84e8ULL);
    } else if (!strcmp(s, "diff")) {
        a[0x1e0 + 5] = 0xff;                                                 /* the alias differs five bytes into the block */
        ios_ill_guest_bytes((GB + 0x1e0ULL), 0x169ff84e8ULL);
    } else if (!strcmp(s, "diff-before")) {
        a[0x1e0 - 3] = 0xee;                                                 /* ...or three bytes before it */
        ios_ill_guest_bytes((GB + 0x1e0ULL), 0x169ff84e8ULL);
    } else if (!strcmp(s, "edge")) {
        /* the block is at the very start of a mapped range: the 16 bytes before it are not there */
        uint8_t *e = page((GB + 0x300000000ULL), 0x4000);
        for (unsigned i = 0; i < 0x4000; i++) e[i] = (uint8_t)(i + 1);
        g_guest_lo = 0;
        ios_ill_guest_bytes((GB + 0x300000000ULL), 0x169ff84e8ULL);
    } else if (!strcmp(s, "cap")) {
        g_guest_lo = 0;
        for (int i = 0; i < 5; i++) ios_ill_guest_bytes((GB + 0x1e0ULL), 0x169ff84e8ULL);
    } else if (!strcmp(s, "bad")) {
        ios_ill_guest_bytes(0, 0x169ff84e8ULL);
        ios_ill_guest_bytes(0x1000, 0x169ff84e8ULL);
        ios_ill_guest_bytes(0x10005, 0x169ff84e8ULL);                         /* inside the first 64 KB + 16 */
        ios_ill_guest_bytes(0x800000000000ULL, 0x169ff84e8ULL);
        ios_ill_guest_bytes(~0ULL, 0x169ff84e8ULL);
        puts("bad-done");
    } else if (!strcmp(s, "unmapped")) {
        g_guest_lo = 0;
        ios_ill_guest_bytes((GB + 0xf00000000ULL), 0x169ff84e8ULL);                  /* nothing there: all ?? */
    }
    return 0;
}
'''

if sys.platform != 'darwin' or not shutil.which(cc):
    print('skip the compiled runs: macOS and a C compiler are needed')
else:
    av_header = (root / 'build/ntdll-unix/ios_av_args_diag.h').read_text()
    with tempfile.TemporaryDirectory(prefix='illguest-') as d:
        d = Path(d)
        (d / 'h.c').write_text(PRELUDE + '\n' + av_header + '\n' + header + '\n' + MAIN)
        c = subprocess.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-Wno-unused-function', '-DGB=%#xULL' % GB, str(d / 'h.c'), '-o', str(d / 'h')],
                           capture_output=True, text=True)
        check('the production header compiles (host cc, -Wall -Wextra -Werror)', c.returncode == 0, c.stderr[-3000:])
        if c.returncode == 0:
            def run(scn):
                return subprocess.run([str(d / 'h'), scn], capture_output=True, text=True)

            def lines(r):
                return [l for l in r.stderr.splitlines() if l.startswith('[ill-guest]')]

            ramp = ' '.join('%02x' % ((0x1e0 - 16 + i) & 0xff) for i in range(64))
            r = run('plain')
            ls = lines(r)
            check('a plain page: one headline with the 64 bytes (16 before the block, 48 from it), the block address, the host pc and "64 of 64 readable"',
                  len(ls) == 2 and ls[0].startswith('[ill-guest] #1 FEX could not translate the block at guest %#x (host pc 0x169ff84e8)' % (GB + 0x1e0))
                  and '(64 of 64 readable): ' + ramp in ls[0], r.stderr)
            check('...and says that no anonymous RWX alias covers it', 'no anonymous RWX alias covers that address' in ls[1], r.stderr)
            r = run('same')
            ls = lines(r)
            check('an alias that agrees: "the two views agree" with the alias pointer', len(ls) == 2 and 'the two views agree' in ls[1]
                  and 'alias pointer %#x' % (GB + 0x1000001e0) in ls[1], r.stderr)
            r = run('diff')
            ls = lines(r)
            check('an alias that differs five bytes into the block: DIFFERENT, +5, the alias bytes with ff at that place',
                  len(ls) == 2 and 'DIFFERENT bytes (first difference at +5 from the block)' in ls[1]
                  and ' '.join(['%02x' % ((0x1e0 - 16 + i) & 0xff) if i != 21 else 'ff' for i in range(64)]) in ls[1], r.stderr)
            r = run('diff-before')
            ls = lines(r)
            check('a difference before the block is reported with a negative offset', len(ls) == 2 and 'first difference at -3 from the block' in ls[1], r.stderr)
            r = run('edge')
            ls = lines(r)
            check('a block at the start of a mapped range: the 16 bytes before it print as ?? and the count says 48 of 64',
                  len(ls) >= 1 and '(48 of 64 readable): ' + ' '.join(['??'] * 16) + ' 01 02 03' in ls[0], r.stderr)
            r = run('unmapped')
            ls = lines(r)
            check('nothing mapped: 0 of 64 readable, all ??', len(ls) >= 1 and '(0 of 64 readable): ' + ' '.join(['??'] * 64) in ls[0], r.stderr)
            r = run('cap')
            heads = [l for l in lines(r) if 'FEX could not translate' in l]
            check('five calls: three reports, then silence', len(heads) == 3 and heads[2].startswith('[ill-guest] #3'), r.stderr)
            r = run('bad')
            check('an address that is no 64-bit guest\'s prints nothing', r.stderr == '' and r.stdout.strip() == 'bad-done', r.stderr + r.stdout)
            check('every line carries the prefix', all(l.startswith('[ill-guest]') for l in run('same').stderr.splitlines()))

print('PASS: [ill-guest]' if ok else 'FAILED: [ill-guest]')
sys.exit(0 if ok else 1)
