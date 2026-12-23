#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[x86-fault]: an OPT-IN report for a 32-bit guest's unhandled access violation or int3 (ios_x86_fault_diag.h); no Wine runs.

Need for Speed: Most Wanted (speed.exe, six logs of three builds and four phones) dies on a read at guest EIP 0x0081AB7A of 0xB514AB6A / 0xB449AB6A
/ 0xB471AB6A, with ECX - EDI = 0xAAAAAAAA in every one; Need for Speed: Underground 2 (SPEED2.EXE, five logs) on an int3 at 0x4405A9 after the menu's
Enter key. Neither log can show the code: the existing [rsp-trunc] line reads a guest address as a host address, and the Battle.net report of build 597
(env.MADEIRA_INT3_X86_DUMP) is for an int3 only and for one launcher entry. This report is the same evidence behind its own switch,
env.MADEIRA_X86_FAULT_DUMP = 1.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
header_path = root / 'build/ntdll-unix/ios_x86_fault_diag.h'
header = header_path.read_text()
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + detail) if (detail and not cond) else ''))
    ok = ok and bool(cond)


vsrc = (root / 'build/ntdll-unix/virtual_ios.c').read_text()
# ---------------------------------------------------------------- compiled runs
cc = os.environ.get('CC', 'cc')
# the window base the compiled runs use (WIN in MAIN): 0x15000000000 on arm64 macOS, 0x5000000000 on Intel
WINS = '0x15000000000' if os.uname().machine == 'arm64' else '0x5000000000'
PRELUDE = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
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
#define IOS_WN32_TEB_WOWOFF 0x40   /* the fake TEB64's WowTebOffset */

/* count every guest-memory read the reports make: the unset switch must make none */
static unsigned long g_reads;
static kern_return_t counting_read( vm_map_t t, mach_vm_address_t a, mach_vm_size_t n, mach_vm_address_t buf, mach_vm_size_t *got )
{
    g_reads++;
    return mach_vm_read_overwrite( t, a, n, buf, got );
}
/* round 624 (A-S12): FEX's block table, faked: the exact EIP for the block at [x28] (0 = not resolved) */
static uint64_t fake_exact;
uint64_t ios_native_rip_from_hostpc( uint64_t bb, uint64_t pc, const char **why )
{
    (void)pc; if (why) *why = fake_exact ? "ok" : "hostPC outside block";
    return bb ? fake_exact : 0;
}
static uint64_t fake_cpustate[8];
/* round 624: virtual_ios.c's views (the memory lock only tried) and allocation ring, faked */
static int fake_lock_busy;
int ios_dump_fault_region_report( void *addr )
{
    if (fake_lock_busy) return 0;
    fprintf( stderr, "[fault-rgn] (fake) addr=%p\n", addr );
    return 1;
}
void ios_x86f_alloc_ring_dump( uint32_t fault ) { fprintf( stderr, "[x86-fault]   WoW64 allocations and frees before the fault (fake) 0x%08x\n", fault ); }
#define mach_vm_read_overwrite counting_read
'''

# the window of the 592 log of Most Wanted: speed.exe 0x400000 (block at 0x81ab75), ntdll 0xfff40000, TEB32 0x302000, PEB32 0x311000
MAIN = r'''
/* arm64 macOS reserves 0x1000000000-0x7000000000 in every process (the M5 Max, build 672): the window moves to
   0x15000000000 there; on the Intel host it stays at 0x5000000000. */
#if defined(__aarch64__)
#define WIN 0x15000000000ULL
#else
#define WIN 0x5000000000ULL
#endif
#define TEB64_G 0x300000u
#define TEB32_G 0x302000u
#define PEB32_G 0x311000u
#define LDR_G   0x350000u
#define EXE     0x400000u
#define EXE_SIZE 0xa00000u
#define BLOCK   0x81ab75u
#define INT3_AT 0x4405a9u

static uint64_t alloc_at(uint64_t a, size_t n)
{
    /* Host page by host page (M5 Max, build 672: 16 KB pages there, 4 KB on the Intel VM): the window's pieces sit at
       4 KB offsets, so two may share a host page; a page an earlier piece already mapped is fine. */
    const uint64_t pg = vm_page_size, lo = a & ~(pg - 1), hi = (a + n + pg - 1) & ~(pg - 1);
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
    return a;
}
static void w32(uint64_t a, uint32_t v) { memcpy((void *)a, &v, 4); }
static void w16(uint64_t a, uint16_t v) { memcpy((void *)a, &v, 2); }

static void ldr_entry(uint32_t e, uint32_t next, uint32_t base, uint32_t size, const char *name, uint32_t namebuf)
{
    size_t n = strlen(name);
    w32(WIN + e, next);
    w32(WIN + e + 0x18, base);
    w32(WIN + e + 0x20, size);
    w16(WIN + e + 0x2c, (uint16_t)(n * 2)); w16(WIN + e + 0x2e, (uint16_t)(n * 2 + 2)); w32(WIN + e + 0x30, namebuf);
    for (size_t i = 0; i <= n; i++) w16(WIN + namebuf + i * 2, (uint16_t)name[i]);
}

/* a PE32 header page at guest address base: two sections, no debug directory (the original executable has none) */
static void pe_header(uint32_t base, uint32_t size, uint32_t stamp)
{
    uint8_t *h = (uint8_t *)(WIN + base);
    uint32_t nt = 0x80, opt = nt + 24;
    h[0] = 'M'; h[1] = 'Z'; w32((uint64_t)h + 0x3c, nt);
    memcpy(h + nt, "PE\0\0", 4);
    w16((uint64_t)h + nt + 4, 0x14c); w16((uint64_t)h + nt + 6, 2); w32((uint64_t)h + nt + 8, stamp);
    w16((uint64_t)h + nt + 20, 0xe0); w16((uint64_t)h + nt + 22, 0x0102);
    w16((uint64_t)h + opt, 0x10b);
    w32((uint64_t)h + opt + 16, 0x3a0000);                  /* AddressOfEntryPoint */
    w32((uint64_t)h + opt + 56, size);                      /* SizeOfImage */
    w32((uint64_t)h + opt + 64, 0x5a5a5a);                  /* CheckSum */
    uint8_t *s = h + opt + 0xe0;
    memcpy(s, ".text\0\0\0", 8); w32((uint64_t)s + 8, 0x6a0000); w32((uint64_t)s + 12, 0x1000); w32((uint64_t)s + 16, 0x6a0000);
    s += 40;
    memcpy(s, ".data\0\0\0", 8); w32((uint64_t)s + 8, 0x300000); w32((uint64_t)s + 12, 0x6a1000); w32((uint64_t)s + 16, 0x200000);
}

struct world { fake_arm_thread_state64_t st; uint64_t teb64; uint64_t gregs[8]; };

static struct world make(void)
{
    static int built;
    struct world w;
    memset(&w, 0, sizeof(w));
    if (!built)
    {
        built = 1;
        alloc_at(WIN + 0x300000, 0x20000);              /* TEB64 page(s), TEB32 at +0x2000, PEB32 at 0x311000 */
        alloc_at(WIN + 0x350000, 0x10000);              /* PEB_LDR_DATA32, entries, names */
        alloc_at(WIN + 0x400000, 0x4000);               /* speed.exe's header page */
        alloc_at(WIN + 0x81a000, 0x4000);               /* the code page of the block (0x81ab75) */
        alloc_at(WIN + 0x430000, 0x4000);               /* the code at the return address 0x433210 */
        alloc_at(WIN + 0x440000, 0x4000);               /* the int3 page (0x4405a9) */
        alloc_at(WIN + 0x1270000, 0x20000);             /* the stack, ESP 0x127fddc, EBP 0x127fdf4 */
        alloc_at(WIN + 0xa6a0000, 0x4000);              /* the heap objects at EAX 0xa6a0110 and EDI 0xa6a00c0 */
        w32(WIN + TEB64_G + 0x40, 0x2000);              /* the fake TEB64's WowTebOffset */
        w32(WIN + TEB32_G + 0x18, TEB32_G);             /* NT_TIB32.Self */
        w32(WIN + TEB32_G + 0x30, PEB32_G);             /* Peb */
        w32(WIN + PEB32_G + 0x0c, LDR_G);               /* LdrData */
        w32(WIN + PEB32_G + 0x44, 0x00000007);          /* TlsBitmapBits: 0, 1, 2 */
        w32(WIN + TEB32_G + 0x04, 0x1280000);           /* StackBase */
        w32(WIN + TEB32_G + 0x08, 0x1200000);           /* StackLimit */
        w32(WIN + TEB32_G + 0xe0c, 0x1200000);          /* DeallocationStack */
        w32(WIN + TEB32_G + 0x34, 0);                   /* LastErrorValue */
        w32(WIN + TEB32_G + 0xbf4, 0xc0000034);         /* LastStatusValue: STATUS_OBJECT_NAME_NOT_FOUND */
        w32(WIN + LDR_G + 0x0c, LDR_G + 0x100);
        w32(WIN + LDR_G + 0x10, LDR_G + 0x200);
        ldr_entry(LDR_G + 0x100, LDR_G + 0x200, EXE, EXE_SIZE, "speed.exe", LDR_G + 0x1000);
        ldr_entry(LDR_G + 0x200, LDR_G + 0x0c, 0xfff40000, 0xaa000, "ntdll.dll", LDR_G + 0x1100);
        pe_header(EXE, EXE_SIZE, 0x4382e1d3);
        w32(WIN + EXE + 0x200, 0xb514ab6a);             /* round 624 (D2 S8 d3): the program holds the fault address there */
        /* the code of the block: a recognisable ramp, the faulting `mov eax,[ecx]` (8b 01) 5 bytes into the block at 0x81ab7a */
        for (uint32_t a = BLOCK - 0x100; a < BLOCK + 0xa0; a++) *(uint8_t *)(WIN + a) = (uint8_t)(a - (BLOCK - 0x100));
        { const uint8_t ins[8] = { 0x33, 0xf6, 0x85, 0xd2, 0x0f, 0x8b, 0x01, 0x90 }; memcpy((void *)(WIN + BLOCK), ins, sizeof(ins)); }
        /* the int3 page: a cc at 0x4405a9 with a ramp around it */
        for (uint32_t a = INT3_AT - 0x100; a < INT3_AT + 0x40; a++) *(uint8_t *)(WIN + a) = (uint8_t)(a - (INT3_AT - 0x100));
        *(uint8_t *)(WIN + INT3_AT) = 0xcc;
        /* the stack: ESP 0x127fddc, the frame chain 0x127fdf4 -> 0x127fe3c -> 0 */
        w32(WIN + 0x127fddc, 0x0a6a00c0);
        w32(WIN + 0x127fde0, 0x00817770);
        w32(WIN + 0x127fdf4, 0x127fe3c);                /* saved ebp */
        w32(WIN + 0x127fdf8, 0x00433210);               /* return address into speed.exe (0x33210) */
        w32(WIN + 0x127fe3c, 0);
        w32(WIN + 0x127fe40, 0xfff8e440 + 0x30);        /* into ntdll */
        /* the objects: EDI's entry (0x50 bytes: a vtable-like word into speed.exe, then fill patterns) and EAX's, the next entry */
        w32(WIN + 0xa6a00c0, 0x0069c4e0);               /* into speed.exe */
        for (uint32_t a = 0xa6a00c4; a < 0xa6a0160; a += 4) w32(WIN + a, 0xaaaaaaaa);
        w32(WIN + 0xa6a0110, 0x0069c4e0);
    }
    ios_jit_rx_base_global = NULL; ios_jit_pool_size_global = 0;
    /* round 624: FEX's CPU state at x28, its first word the faulting block's host address; a call (E8 rel32) ending at 0x433210 */
    fake_cpustate[0] = 0x16a937260; w.st.__x[28] = (uint64_t)(uintptr_t)fake_cpustate;
    *(uint8_t *)(WIN + 0x43320b) = 0xe8;
    w.teb64 = WIN + TEB64_G;
    w.st.__x[19] = WIN;
    w.st.__x[18] = w.teb64;
    /* the host registers of the 592 log: x4 EAX, x7 ECX, x5 EDX, x6 EBX, x8 ESP, x9 EBP, x10 ESI, x11 EDI */
    w.st.__x[4] = 0xa6a0110; w.st.__x[7] = 0xb514ab6a; w.st.__x[5] = 0; w.st.__x[6] = 0;
    w.st.__x[8] = 0x127fddc; w.st.__x[9] = 0x127fdf4; w.st.__x[10] = 0; w.st.__x[11] = 0xa6a00c0;
    /* FEX order RAX RCX RDX RBX RSP RBP RSI RDI, for the int3 call */
    w.gregs[0] = 0; w.gregs[1] = 0; w.gregs[2] = 0x82804c; w.gregs[3] = 6;
    w.gregs[4] = 0x127fddc; w.gregs[5] = 0x127fdf4; w.gregs[6] = 0xaa; w.gregs[7] = 0xa6a00c0;
    return w;
}

static void guarded_av(struct world *w, uint64_t block, uint64_t host_addr)
{
    /* the call site of signal_arm64_ios.c: nothing but the guard in front of the call */
    if (ios_x86_fault_enabled()) ios_x86_fault_av(&w->st, w->teb64, block, host_addr, -1);
}
static void guarded_int3(struct world *w)
{
    if (ios_x86_fault_enabled()) ios_x86_fault_int3(&w->st, w->teb64, w->gregs, INT3_AT + 1);
}

int main(int argc, char **argv)
{
    const char *s = argc > 1 ? argv[1] : "";
    struct world w;

    if (!strcmp(s, "enabled")) { printf("enabled=%d\n", ios_x86_fault_enabled()); return 0; }
    w = make();
    if (!strcmp(s, "av")) { guarded_av(&w, BLOCK, WIN + 0xb514ab6a); printf("reads=%lu\n", g_reads); return 0; }
    if (!strcmp(s, "off")) { guarded_av(&w, BLOCK, WIN + 0xb514ab6a); guarded_int3(&w); printf("enabled=%d reads=%lu\n", ios_x86_fault_enabled(), g_reads); return 0; }
    if (!strcmp(s, "int3")) { guarded_int3(&w); return 0; }
    if (!strcmp(s, "ceg")) {   /* round 660 (M130): the same int3 three times, two more int3 addresses, then the fault */
        guarded_int3(&w); guarded_int3(&w); guarded_int3(&w);
        if (ios_x86_fault_enabled()) { ios_x86_fault_int3(&w.st, w.teb64, w.gregs, INT3_AT + 0x11); ios_x86_fault_int3(&w.st, w.teb64, w.gregs, INT3_AT + 0x21); }
        guarded_av(&w, BLOCK, WIN + 0xb514ab6a);
        return 0;
    }
    if (!strcmp(s, "repeat")) {
        guarded_av(&w, BLOCK, WIN + 0xb514ab6a); guarded_av(&w, BLOCK, WIN + 0xb514ab6a);          /* the redelivery of the same fault */
        guarded_av(&w, BLOCK, WIN + 0xb449ab6a); guarded_av(&w, BLOCK + 8, WIN + 0xb449ab6a);       /* two other faults */
        guarded_av(&w, BLOCK, WIN + 0xb471ab6a); guarded_av(&w, BLOCK, WIN + 0xb472ab6a);          /* over the cap of 3 */
        return 0;
    }
    if (!strcmp(s, "benign")) {
        ios_x86_fault_av(&w.st, w.teb64, BLOCK, 0x7000000000ULL + 0x1000, -1);                  /* an address outside this window */
        ios_x86_fault_av(&w.st, w.teb64, 0x140001000ULL, WIN + 0xb514ab6a, -1);                   /* a 64-bit rip */
        w.st.__x[19] = 0x5000000010ULL; ios_x86_fault_av(&w.st, w.teb64, BLOCK, WIN + 0x1000, -1);   /* x19 is no window base */
        w.st.__x[19] = 0; ios_x86_fault_av(&w.st, w.teb64, BLOCK, 0x1000, -1);
        w.st.__x[19] = WIN; w.st.__x[18] = 0;
        ios_x86_fault_av(&w.st, 0, BLOCK, WIN + 0xb514ab6a, -1);                                  /* no TEB (x18 and the lookup both empty) */
        w.st.__x[18] = w.teb64;
        ios_x86_fault_report(&w.st, w.teb64, NULL, BLOCK, 0x1000, -1);                           /* no registers */
        ios_x86_fault_int3(&w.st, w.teb64, w.gregs, 1);                                          /* no address */
        printf("benign-done reads=%lu\n", g_reads);
        return 0;
    }
    if (!strcmp(s, "exact")) { fake_exact = BLOCK + 5; guarded_av(&w, BLOCK, WIN + 0xb514ab6a); guarded_av(&w, BLOCK, WIN + 0xb514ab6a); return 0; }
    if (!strcmp(s, "stk")) { fake_exact = 0; w.st.__x[9] = 0; guarded_av(&w, BLOCK, WIN + 0xb514ab6a); return 0; }
    if (!strcmp(s, "noteb")) { w32(WIN + TEB32_G + 0x18, 0x999000); guarded_av(&w, BLOCK, WIN + 0xb514ab6a); w32(WIN + TEB32_G + 0x18, TEB32_G); return 0; }
    if (!strcmp(s, "readable")) {
        /* round 624 (E1 S17 a1): a write to a readable page (speed.exe's header) is no report and takes none of the three */
        guarded_av(&w, BLOCK, WIN + EXE + 0x10); guarded_av(&w, BLOCK + 1, WIN + EXE + 0x20);
        guarded_av(&w, BLOCK, WIN + 0xb514ab6a);
        return 0;
    }
    if (!strcmp(s, "busy")) { fake_lock_busy = 1; guarded_av(&w, BLOCK, WIN + 0xb514ab6a); return 0; }
    if (!strcmp(s, "nostack")) { w.st.__x[8] = 0x6000000; w.st.__x[9] = 0x6000010; guarded_av(&w, BLOCK, WIN + 0xb514ab6a); return 0; }
    if (!strcmp(s, "nowhere")) {
        /* round 630 (agents O3 S10/S15, A1 S22): FEX's frame, State.rip at +0x18 and the registers at +0x20 (RAX RCX RDX RBX RSP RBP RSI
         * RDI); ESP points at the return address 0x433210 (a direct call before it, in speed.exe) */
        static uint64_t frame[16];
        uint64_t fr = (uint64_t)(uintptr_t)frame;
        frame[4] = 0x11; frame[5] = 0x22; frame[6] = 0x33; frame[7] = 0x44;
        frame[8] = 0x127fdf8; frame[9] = 0x127fe3c; frame[10] = 0x55; frame[11] = 0x66;
        if (ios_x86_fault_enabled()) ios_x86_fault_branch_nowhere(&w.st, w.teb64, fr, 0, "null-call");              /* a NULL call */
        if (ios_x86_fault_enabled()) ios_x86_fault_branch_nowhere(&w.st, w.teb64, fr, BLOCK, "null-call");          /* code is there: nothing */
        if (ios_x86_fault_enabled()) ios_x86_fault_branch_nowhere(&w.st, w.teb64, 0, 0, "null-call");               /* no frame: nothing */
        if (ios_x86_fault_enabled()) ios_x86_fault_branch_nowhere(&w.st, w.teb64, fr, 0x262c1234, "null-call");     /* nothing mapped there */
        if (ios_x86_fault_enabled()) ios_x86_fault_branch_nowhere(&w.st, w.teb64, fr, 0x100, "wow-low-rip");
        if (ios_x86_fault_enabled()) ios_x86_fault_branch_nowhere(&w.st, w.teb64, fr, 0x200, "wow-low-rip");        /* a fourth: over the cap */
        printf("nowhere-done reads=%lu\n", g_reads);
        return 0;
    }
    if (!strcmp(s, "jump")) {
        /* round 669 (agent C SD-1; Sleeping Dogs 4WEW0M): a jmp or ret to 0xFFFFFFFE: the dword at ESP is 0 (no call); *(x28) is the
         * translated block, whose entry FEX's block table gives as BLOCK */
        static uint64_t frame[16];
        uint64_t fr = (uint64_t)(uintptr_t)frame;
        frame[0] = 0x16e31ad70ULL; frame[4] = 0x11; frame[5] = 0x22; frame[8] = 0x127fe40; frame[9] = 0x127fe80;
        w32(WIN + 0x127fe40, 0);
        fake_exact = BLOCK;
        if (ios_x86_fault_enabled()) ios_x86_fault_branch_nowhere(&w.st, w.teb64, fr, 0xfffffffe, "null-call");
        fake_exact = 0;
        frame[0] = 0;
        if (ios_x86_fault_enabled()) ios_x86_fault_branch_nowhere(&w.st, w.teb64, fr, 0xfffffffe, "null-call");    /* no block: one line */
        printf("jump-done\n");
        return 0;
    }
    return 0;
}
'''

if sys.platform != 'darwin' or not shutil.which(cc):
    print('skip the compiled runs: macOS and a C compiler are needed')
else:
    av_header = (root / 'build/ntdll-unix/ios_av_args_diag.h').read_text()
    null_header = (root / 'build/ntdll-unix/ios_wow_null_diag.h').read_text()
    i3_header = (root / 'build/ntdll-unix/ios_int3_x86_diag.h').read_text()
    with tempfile.TemporaryDirectory(prefix='x86fault-') as d:
        d = Path(d)
        (d / 'h.c').write_text(PRELUDE + '\n' + av_header + '\n' + null_header + '\n' + i3_header + '\n' + header + '\n' + MAIN)
        c = subprocess.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-Wno-unused-function', str(d / 'h.c'), '-o', str(d / 'h')],
                           capture_output=True, text=True)
        check('the production header compiles (host cc, -Wall -Wextra -Werror)', c.returncode == 0, c.stderr[-3000:])
        if c.returncode == 0:
            def run(scn, **env):
                e = {k: v for k, v in os.environ.items() if k != 'MADEIRA_X86_FAULT_DUMP'}
                e.update(env)
                return subprocess.run([str(d / 'h'), scn], capture_output=True, text=True, env=e)

            def lines(r):
                return [l for l in r.stderr.splitlines() if l.startswith('[x86-fault]')]

            vals = {}
            for v in (None, '', '0', '11', 'true', ' 1', '1 ', 'yes', '2', '1'):
                r = run('enabled') if v is None else run('enabled', MADEIRA_X86_FAULT_DUMP=v)
                vals[v] = r.stdout.strip()
            check('only the exact value 1 turns the report on (unset, "", 0, 11, true, " 1", "1 ", yes, 2: off)',
                  vals[None] == 'enabled=0' and vals[''] == 'enabled=0' and all(vals[v] == 'enabled=0' for v in ('0', '11', 'true', ' 1', '1 ', 'yes', '2'))
                  and vals['1'] == 'enabled=1', str(vals))
            r = run('off')
            check('with the switch unset the access violation and the int3 print nothing and read no guest memory at all (with a window ready to be read)',
                  r.stderr == '' and r.stdout.strip() == 'enabled=0 reads=0', r.stderr + r.stdout)
            r = run('off', MADEIRA_X86_FAULT_DUMP='0')
            check('...nor with the value 0', r.stderr == '' and r.stdout.strip() == 'enabled=0 reads=0', r.stderr + r.stdout)

            r = run('av', MADEIRA_X86_FAULT_DUMP='1')
            ls = lines(r)
            allv = r.stderr.splitlines()
            if os.environ.get('X86F_DEBUG'):
                print(r.stderr)
            check('the headline: the fault address, the block and its module+RVA, the registers of the 592 log',
                  ls and ls[0].startswith('[x86-fault] #1 a 32-bit guest faulted at guest 0xb514ab6a in the block that starts at guest 0x0081ab75 (speed.exe+0x41ab75), '
                                          'window ' + WINS + ', 2 modules in the PEB32 list;')
                  and 'EAX=0xa6a0110 ECX=0xb514ab6a EDX=0x0 EBX=0x0 ESI=0x0 EDI=0xa6a00c0 EBP=0x127fdf4 ESP=0x127fddc' in ls[0], r.stderr)
            check('the fault address minus each register shows the pattern: -EDI=0xaaaaaaaa, and -ECX=0x0',
                  any('fault address minus each register (mod 2^32):' in l and '-EDI=0xaaaaaaaa' in l and '-ECX=0x0' in l and '-EAX=0xaaaaaa5a' in l for l in ls), r.stderr)
            check('no register points into a module', any('registers that point into a module: none' in l for l in ls), r.stderr)
            check('the thread facts: stack range and depth, last error and status, the TLS bitmap (3 of 64 taken)',
                  any('thread TEB32=0x302000 PEB32=0x311000 StackBase=0x1280000 StackLimit=0x1200000 DeallocationStack=0x1200000 (ESP is 0x224 below the base) '
                      'LastErrorValue=0x0 LastStatusValue=0xc0000034 TlsBitmapBits=0x0000000000000007 (3 of 64 taken) TlsExpansionSlots=0x0' in l for l in ls), r.stderr)
            check('the module list: the program and ntdll.dll',
                  any('modules (name=base/size): speed.exe=0x400000/0xa00000 ntdll.dll=0xfff40000/0xaa000' in l for l in ls), r.stderr)
            check('the PE identity of the program: stamp, SizeOfImage, CheckSum, the sections (the helper\'s own prefix)',
                  any(l.startswith('[int3-x86]   image speed.exe base=0x400000 ldr-size=0xa00000: machine=0x14c magic=0x10b TimeDateStamp=0x4382e1d3 SizeOfImage=0xa00000 CheckSum=0x5a5a5a ')
                      for l in allv)
                  and any(l.startswith('[int3-x86]   image speed.exe sections: .text@0x1000+0x6a0000(raw 0x6a0000) .data@0x6a1000+0x300000(raw 0x200000)') for l in allv), r.stderr)
            check('96 words of stack in 12 rows from ESP, the first being the saved EDI and the return into the program',
                  len([l for l in ls if ' stack ESP+0x' in l]) == 12 and any('stack ESP+0x000: 0a6a00c0 00817770 ' in l for l in ls), r.stderr)
            check('the stack words that point into a module: +0x004 = speed.exe+0x417770, +0x01c = speed.exe+0x33210 (the return address)',
                  any('stack words that point into a module (' in l and '+0x004=00817770(speed.exe+0x417770)' in l and '+0x01c=00433210(speed.exe+0x33210)' in l for l in ls), r.stderr)
            check('the EBP chain: the frame, its return address with module+RVA, then it ends at the NULL saved ebp',
                  any('frame #0 ebp=0x127fdf4 saved-ebp=0x127fe3c return=0x00433210 (speed.exe+0x33210)' in l for l in ls)
                  and any('frame #1 ebp=0x127fe3c saved-ebp=0x0 return=0xfff8e470 (ntdll.dll+0x4e470)' in l for l in ls)
                  and not any('frame #2' in l for l in ls), r.stderr)
            check('the code of the block: 256 bytes before and 160 after, rows of 32, the constructed instruction bytes at +0 and the ramp before',
                  any(l.startswith('[x86-fault]   code block: 256 bytes before and 160 after guest 0x0081ab75 (speed.exe+0x41ab75) (416 of 416 readable)') for l in allv)
                  and any(l.startswith('[x86-fault]   code block -256: 00 01 02 03 04 05 06 07') for l in allv)
                  and any(l.startswith('[x86-fault]   code block +0: 33 f6 85 d2 0f 8b 01 90 ') for l in allv), r.stderr)
            check('the code before the first return address (64 before, 8 after)',
                  any(l.startswith('[x86-fault]   code ret#0: 64 bytes before and 8 after guest 0x00433210 (speed.exe+0x33210) (72 of 72 readable)') for l in allv), r.stderr)
            check('the objects: EAX and EDI (96 bytes, three rows each, the program\'s address with module+RVA, the fill pattern); ECX, which is unreadable, is left out',
                  any('[EDI=0xa6a00c0]+0x00: 69c4e0(speed.exe+0x29c4e0) aaaaaaaa aaaaaaaa aaaaaaaa' in l for l in ls)
                  and len([l for l in ls if '[EDI=0xa6a00c0]+0x' in l]) == 3 and any('[EAX=0xa6a0110]+0x00: 69c4e0(speed.exe+0x29c4e0)' in l for l in ls)
                  and any('[EBP=0x127fdf4]+0x00:' in l for l in ls) and not any('[ECX=' in l for l in ls) and not any('[EBX=' in l or '[ESI=' in l for l in ls), r.stderr)
            check('the report ends with a marker and every line of this report carries one of the two prefixes (round 624: and the views\' [fault-rgn])',
                  ls and ls[-1].endswith('end of report #1')
                  and all(l.startswith(('[x86-fault]', '[int3-x86]', '[fault-rgn]')) for l in allv if l and not l.startswith('reads=')), r.stderr)
            check('round 624 (E1 S17 a2): the views around the fault, EBP and EDI (one place a page: ECX is the fault\'s page; ESI, EBX, EDX are 0)',
                  [l for l in ls if l.startswith('[x86-fault]   views around ')] == ['[x86-fault]   views around fault=0xb514ab6a:',
                                                                                 '[x86-fault]   views around EBP=0x0127fdf4:',
                                                                                 '[x86-fault]   views around EDI=0x0a6a00c0:']
                  and len([l for l in allv if l.startswith('[fault-rgn] (fake) addr=%#x' % (int(WINS, 16) + 0xb514ab6a))]) == 1, r.stderr)
            check('round 624 (D2 S8 d2): the allocations before the fault, after the views', any(l.startswith('[x86-fault]   WoW64 allocations and frees before the fault (fake) 0xb514ab6a') for l in ls), r.stderr)
            check('round 624 (D2 S8 d3): the image holds the fault address at speed.exe+0x200, the one place',
                  any(l.startswith('[x86-fault]   the image speed.exe holds the fault address 0xb514ab6a as a dword at 1 place(s): speed.exe+0x200 (') for l in ls), r.stderr)
            check('the number of lines is bounded (a report is under 100 lines)', 25 < len(allv) < 100, str(len(allv)))
            check('round 624 (A-S12): an unresolved exact EIP keeps the old headline and adds one note that the block is FEX\'s State.rip',
                  len([l for l in ls if l.startswith("[x86-fault]   note: the block above is FEX's State.rip (0x0081ab75)")]) == 1
                  and any('note:' in l and '(hostPC outside block)' in l for l in ls), r.stderr)
            check('it did read guest memory (the switch is on)', int(re.search(r'reads=(\d+)', r.stdout).group(1)) > 20, r.stdout)

            r = run('exact', MADEIRA_X86_FAULT_DUMP='1')
            ls = lines(r)
            allv = r.stderr.splitlines()
            check('round 624 (A-S12): the exact EIP from FEX\'s block table names the faulting instruction, State.rip is said to be the last block entry',
                  ls and ls[0].startswith('[x86-fault] #1 a 32-bit guest faulted at guest 0xb514ab6a at EIP 0x0081ab7a (speed.exe+0x41ab7a) '
                                          '[exact: the block table of FEX for host pc 0x')
                  and 'State.rip=0x0081ab75 is only the last block entry], window ' + WINS + ', 2 modules in the PEB32 list;' in ls[0]
                  and not any('note:' in l for l in ls), r.stderr)
            check('...the code window is the instruction\'s ("eip"), its bytes at +0 are the faulting mov eax,[ecx], and the PE identity is the program\'s',
                  any(l.startswith('[x86-fault]   code eip: 256 bytes before and 160 after guest 0x0081ab7a (speed.exe+0x41ab7a)') for l in allv)
                  and any(l.startswith('[x86-fault]   code eip +0: 8b 01 90 08 09 0a') for l in allv)
                  and any(l.startswith('[int3-x86]   image speed.exe base=0x400000') for l in allv), r.stderr)
            check('...and the repeat of the same fault is still no second report (the dedupe keys on State.rip)',
                  len([l for l in ls if ' a 32-bit guest faulted ' in l]) == 1, r.stderr)
            r = run('stk', MADEIRA_X86_FAULT_DUMP='1')
            ls = lines(r)
            allv = r.stderr.splitlines()
            check('round 624 (A-S12): with no EBP chain the code before the call-preceded return addresses on the stack is printed ("stk#N"), '
                  'a data word into the program is not',
                  not any('frame #' in l for l in ls)
                  and any(l.startswith('[x86-fault]   code stk#0: 64 bytes before and 8 after guest 0x00433210 (speed.exe+0x33210)') for l in allv)
                  and not any('code stk#' in l and '0x00817770' in l for l in allv)
                  and len([l for l in allv if '   code stk#' in l and 'bytes before' in l]) <= 8, r.stderr)

            r = run('nowhere', MADEIRA_X86_FAULT_DUMP='1')
            allv = r.stderr.splitlines()
            heads = [l for l in allv if ' a 32-bit guest branched to ' in l]
            rets = [l for l in allv if l.startswith('[x86-fault] #') and 'the return address at ESP of a 32-bit call' in l]
            check('round 630: a branch where no code is: three headers at most (a NULL call, a target nothing maps, a low address), none for a '
                  'target with code or without a frame; each names the dword at ESP and is followed by a report around that return address',
                  len(heads) == 3 and heads[0] == '[x86-fault] null-call: a 32-bit guest branched to 0x00000000, where no code is; the dword at '
                  'ESP=0x0127fdf8 is 0x00433210 (the return address when a call went there); the report below is around it'
                  and '0x262c1234' in heads[1] and heads[2].startswith('[x86-fault] wow-low-rip: a 32-bit guest branched to 0x00000100')
                  and len(rets) == 3 and rets[0].startswith('[x86-fault] #1 the return address at ESP of a 32-bit call that went where no code is: '
                  'guest 0x00433210 (speed.exe+0x33210)') and 'ESP=0x127fdf8' in rets[0] and 'EAX=0x11 ECX=0x22' in rets[0], r.stderr[-1500:])
            check('round 630: the report around the return address has the code window labelled ret (the E8 before it), the stack and no access '
                  'lines; a target nothing maps also gets the allocation ring for that address',
                  any(l.startswith('[x86-fault]   code ret ') for l in allv) and not any('fault address minus' in l for l in allv)
                  and any(l == '[x86-fault]   WoW64 allocations and frees before the fault (fake) 0x262c1234' for l in allv)
                  and sum(1 for l in allv if 'WoW64 allocations and frees before the fault (fake)' in l) == 1
                  and 'nowhere-done' in r.stdout, r.stderr[-1500:])
            r = run('jump', MADEIRA_X86_FAULT_DUMP='1')
            allv = r.stderr.splitlines()
            check('round 669 (SD-1): a jump to 0xFFFFFFFE without a call is reported from the block that jumped: its entry, the registers and the '
                  'code window labelled block; without a block one line says so',
                  any(l.startswith('[x86-fault] null-call: a 32-bit guest branched to 0xfffffffe, where no code is; the dword at ESP=0x0127fe40 is '
                                   '0x00000000 (the return address when a call went there); no call: the report below is around the block that jumped')
                      for l in allv)
                  and any(l.startswith('[x86-fault] #1 a 32-bit guest left the block that starts at guest 0x0081ab75') and 'EAX=0x11 ECX=0x22' in l
                          and 'ESP=0x127fe40' in l for l in allv)
                  and any(l.startswith('[x86-fault]   code block ') for l in allv)
                  and any(l == '[x86-fault] null-call: the block that jumped could not be named (no block)' for l in allv)
                  and 'jump-done' in r.stdout, r.stderr[-2500:])
            r = run('nowhere')
            check('round 630: without the switch the branch-to-nowhere path prints and reads nothing',
                  r.stderr == '' and r.stdout.strip() == 'nowhere-done reads=0', r.stderr + r.stdout)
            r = run('int3', MADEIRA_X86_FAULT_DUMP='1')
            ls = lines(r)
            allv = r.stderr.splitlines()
            check('an int3: its own headline (not a fault), the registers of the Underground 2 log, and the code window labelled int3 with the cc at +0',
                  ls and ls[0].startswith('[x86-fault] #1 a 32-bit guest executed int3 at guest 0x004405a9 (speed.exe+0x405a9), window ' + WINS + ', 2 modules')
                  and 'EAX=0x0 ECX=0x0 EDX=0x82804c EBX=0x6 ESI=0xaa EDI=0xa6a00c0 EBP=0x127fdf4 ESP=0x127fddc' in ls[0]
                  and not any('fault address minus' in l for l in ls)
                  and any(l.startswith('[x86-fault]   code int3 +0: cc ') for l in allv), r.stderr)
            check('round 624: an int3 has no views, no allocations and no image scan (they are for an access)',
                  not any('views around' in l or 'WoW64 allocations' in l or 'holds the fault address' in l for l in ls) and not any(l.startswith('[fault-rgn]') for l in allv), r.stderr)
            r = run('readable', MADEIRA_X86_FAULT_DUMP='1')
            heads = [l for l in lines(r) if ' a 32-bit guest faulted ' in l]
            check('round 624 (E1 S17 a1): two writes to a readable page take no report; the wild pointer after them is report #1',
                  len(heads) == 1 and heads[0].startswith('[x86-fault] #1 a 32-bit guest faulted at guest 0xb514ab6a'), r.stderr)
            r = run('busy', MADEIRA_X86_FAULT_DUMP='1')
            check('round 624 (E1 S17 a2): a busy memory lock is said, the report goes on', len([l for l in lines(r) if 'the memory lock was busy: not read' in l]) == 3
                  and any(l.endswith('end of report #1') for l in lines(r)), r.stderr)

            r = run('repeat', MADEIRA_X86_FAULT_DUMP='1')
            heads = [l for l in lines(r) if ' a 32-bit guest faulted ' in l]
            check('seven calls: the redelivery of one fault is not a report, three reports at most, then silence',
                  len(heads) == 3 and '0xb514ab6a' in heads[0] and '0xb449ab6a' in heads[1] and '0xb449ab6a' in heads[2] and '0x0081ab7d' in heads[2], r.stderr)
            r = run('ceg', MADEIRA_X86_FAULT_DUMP='1')
            i3 = [l for l in lines(r) if ' a 32-bit guest executed int3 at guest ' in l]
            avs = [l for l in lines(r) if ' a 32-bit guest faulted ' in l]
            check('round 660 (M130): one report per int3 address, at most two int3 reports, and the fault after them still gets its report (#3)',
                  len(i3) == 2 and '0x004405a9' in i3[0] and '0x004405b9' in i3[1] and len(avs) == 1 and avs[0].startswith('[x86-fault] #3 ')
                  and not any('0x004405c9' in l for l in i3), r.stderr)
            r = run('benign', MADEIRA_X86_FAULT_DUMP='1')
            check('an address outside the window, a 64-bit rip, a thread state without a 4 GB window base, no TEB, no registers and no address print nothing and read nothing',
                  r.stderr == '' and r.stdout.strip() == 'benign-done reads=0', r.stderr + r.stdout)
            r = run('noteb', MADEIRA_X86_FAULT_DUMP='1')
            ls = lines(r)
            check('a TEB32 whose Self does not match: no modules, but the registers, the stack and the code still print',
                  ls and '0 modules' in ls[0] and 'no module' in ls[0] and any(' stack ESP+0x000:' in l for l in ls)
                  and any('code block +0: 33 f6 85 d2' in l for l in r.stderr.splitlines()), r.stderr)
            r = run('nostack', MADEIRA_X86_FAULT_DUMP='1')
            ls = lines(r)
            check('an unreadable stack says so, and the code and the objects still print', any('guest stack at ESP=0x6000000 is not readable' in l for l in ls)
                  and any('code block +0:' in l for l in r.stderr.splitlines()) and not any('frame #0' in l for l in ls), r.stderr)

# ---------------------------------------------------------------- virtual_ios.c's allocation ring (round 624, agents E1 S17 and D2 S8)
ring_src = vsrc[vsrc.index('#define IOS_X86F_RING 64'):vsrc.index("/* Guest band only: FEX's own arenas and the JIT pool would bury the signal. */")]
RING_MAIN = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef unsigned long long UINT64; typedef size_t SIZE_T; typedef unsigned int ULONG; typedef uintptr_t ULONG_PTR;
typedef struct { struct { void *UniqueProcess, *UniqueThread; } ClientId; } TEB;
static TEB teb = { { 0, (void *)0x9c } };
static TEB *NtCurrentTeb( void ) { return &teb; }
#if defined(__aarch64__)   /* the window of MAIN (arm64 macOS reserves 0x1000000000-0x7000000000) */
static ULONG_PTR win = 0x15000000000ULL;
#else
static ULONG_PTR win = 0x5000000000ULL;
#endif
ULONG_PTR ios_wow_base( void ) { return win; }
static unsigned int now_ms = 1000;
static unsigned int ios_vh_ms( void ) { return now_ms; }
int ios_x86_fault_switch( void ) { return 1; }
@RING@
int main( int argc, char **argv )
{
    if (argc > 1)
    {   /* build 666 (issue #53): the large allocations and the line that says where the fault address came from */
        ios_x86f_ring_note( win + 0x10010000, 0x40000000, 0x2000, 0x04, 0, 0 );   /* a 1 GB reserve inside the window */
        for (unsigned i = 0; i < 70; i++) ios_x86f_ring_note( win + 0x60000000 + i * 0x10000, 0x1000, 0x1000, 0x04, 0, 0 );   /* rolls the 64-ring */
        ios_x86f_ring_note( win + 0x70000000, 0x180000, 0x1000, 0x04, 0, 0 );     /* 1.5 MB, the newest */
        ios_x86f_jumbo_note( 0x3bc00000, 0x40000000, 0 );                          /* RMKNG6: an outside jumbo, guest-visible 0x3bc00000 */
        ios_x86f_alloc_ring_dump( 0x30000000 );                                    /* inside the 1 GB reserve, which only the big ring still has */
        ios_x86f_alloc_ring_dump( 0x7bc00000 );                                    /* the outside jumbo's base + 1 GB */
        ios_x86f_alloc_ring_dump( 0xb8c00000 );                                    /* a computed address */
        ios_x86f_alloc_ring_dump( 0x70000010 );                                    /* inside the newest allocation */
        /* round 669 (B S2 d1; Isaac): a 4 MB VirtualAlloc2 placement outside the window; the program writes at its low 32 bits + 0x10 */
        ios_x86f_ring_note( 0x71b3a40000ULL, 0x400000, 0x3000, 0x04, 0, 0 );
        ios_x86f_alloc_ring_dump( 0xb3a40010 );
        return 0;
    }
    ios_x86f_alloc_ring_dump( 0x1234 );                                         /* nothing yet */
    /* Unreal Gold EQ6DMS: the 64 KB texture view, a 756 KB view released before the storm; the fault one row past the end */
    ios_x86f_ring_note( win + 0x07a30000, 0x10000, 0x3000, 0x04, 0, 0 );
    now_ms += 5; ios_x86f_ring_note( win + 0x07a40000, 0xbd000, 0x8000, 0, 1, 0 );
    now_ms += 5; ios_x86f_ring_note( 0x7000000000ULL, 0x1000, 0x1000, 0x04, 0, 0 );  /* outside the window: not kept */
    now_ms += 10;
    ios_x86f_alloc_ring_dump( 0x07a40010 );
    /* the ring keeps the last 64 */
    for (unsigned i = 0; i < 70; i++) ios_x86f_ring_note( win + 0x10000000 + i * 0x10000, 0x1000, 0x1000, 0x04, 0, win + 0x10000000 + i * 0x10000 );
    ios_x86f_alloc_ring_dump( 0x07a3fff0 );
    /* round 630 (O3 S15, Jet Set Radio): a request for 0x262c0000 placed at 0x062c0000, in host and in guest form, and a section view */
    ios_x86f_ring_note( win + 0x062c0000, 0x180000, 0x3000, 0x40, 0, win + 0x262c0000 );
    ios_x86f_ring_note( win + 0x062c0000, 0x180000, 0x3000, 0x40, 0, 0x262c0000 );
    ios_x86f_ring_note( win + 0x06500000, 0x10000, 0x40000, 0x20, 0, 0 );
    ios_x86f_alloc_ring_dump( 0x062c1000 );
    win = 0; ios_x86f_ring_note( 0x5000001000ULL, 0x1000, 0x1000, 0x04, 0, 0 );     /* no window (a 64-bit process): not kept */
    ios_x86f_alloc_ring_dump( 0 );
    return 0;
}
"""
if sys.platform == 'darwin' and shutil.which(cc):
    with tempfile.TemporaryDirectory(prefix='x86ring-') as d:
        d = Path(d)
        (d / 'r.c').write_text(RING_MAIN.replace('@RING@', ring_src))
        c = subprocess.run([cc, '-std=gnu11', '-Wall', '-Werror', '-Wno-unused-function', '-fsanitize=address,undefined', str(d / 'r.c'), '-o', str(d / 'r')],
                           capture_output=True, text=True)
        check('round 624: the allocation ring of virtual_ios.c compiles on the host (ASan, UBSan, -Werror)', c.returncode == 0, c.stderr[-3000:])
        if c.returncode == 0:
            r = subprocess.run([str(d / 'r')], capture_output=True, text=True, env=dict(os.environ, ASAN_OPTIONS='symbolize=0'))
            allout = [l for l in r.stderr.splitlines() if l.startswith('[x86-fault]')]
            # build 666: the large-allocation lines and the "where from" line follow every dump; the round 624/630 checks read the rest
            new_lines = ('[x86-fault]   allocations and frees of 1 MB or more', '[x86-fault]     big #', '[x86-fault]   the fault address ',
                         '[x86-fault]   allocations and frees OUTSIDE', '[x86-fault]     out #')   # round 669 (B S2 d1)
            out = [l for l in allout if not l.startswith(new_lines)]
            check('build 666: every dump ends with the large allocations and one line that says where the fault address came from',
                  sum(l.startswith('[x86-fault]   the fault address ') for l in allout) == sum(l.startswith('[x86-fault]   WoW64') for l in allout) == 5
                  and '[x86-fault]   the fault address 0x00001234 lies in none of the recorded allocations, large allocations, jumbo reserves or outside placements (a computed address)' in allout,
                  '\n'.join(allout[:4]))
            r2 = subprocess.run([str(d / 'r'), 'big'], capture_output=True, text=True, env=dict(os.environ, ASAN_OPTIONS='symbolize=0'))
            big = [l for l in r2.stderr.splitlines() if l.startswith('[x86-fault]   the fault address ')]
            check('build 666: a fault inside a 1 GB reserve the 64-ring has lost is found in the big ring; the outside jumbo base + 1 GB, a computed '
                  'address and the newest allocation are each named',
                  len(big) == 5
                  and big[0] == '[x86-fault]   the fault address 0x30000000 lies inside allocation big #0 (0x10010000+0x40000000)'
                  and big[1] == '[x86-fault]   the fault address 0x7bc00000 lies at the guest-visible base of jumbo reserve #1 + 0x40000000 (0x3bc00000+0x40000000, OUTSIDE its window)'
                  and big[2] == '[x86-fault]   the fault address 0xb8c00000 lies in none of the recorded allocations, large allocations, jumbo reserves or outside placements (a computed address)'
                  and big[3] == '[x86-fault]   the fault address 0x70000010 lies inside allocation #71 (0x70000000+0x180000)', '\n'.join(big) + r2.stderr[-1500:])
            outl = [l for l in r2.stderr.splitlines() if l.startswith('[x86-fault]     out #')]
            check('round 669 (B S2 d1): a placement outside the window is kept apart and a fault at its low 32 bits is named',
                  big[4] == '[x86-fault]   the fault address 0xb3a40010 lies at the low 32 bits of the OUTSIDE placement out #0 (host 0x71b3a40000+0x400000, '
                            'type=0x3000): a pointer the program was handed outside its window and cut'
                  and outl == ['[x86-fault]     out #0 alloc 0x71b3a40000+0x400000 type=0x3000 tid=009c 0 ms ago (low 32 bits 0xb3a40000)  <== the fault is inside its low 32 bits'], '\n'.join(big) + '\n' + '\n'.join(outl))
            check('an empty ring says so', out[0].endswith('(0 in all, the last 0, guest addresses): none recorded'), '\n'.join(out[:3]))
            check('Unreal Gold\'s shape: the fault is 16 bytes past the texture view\'s end and inside the view released after it; an address outside the window is not kept',
                  out[1].endswith('(2 in all, the last 2, guest addresses):')
                  and out[2] == '[x86-fault]     #0 alloc 0x07a30000+0x10000 type=0x3000 prot=0x4 tid=009c 20 ms ago  <== the fault is past its end'
                  and out[3] == '[x86-fault]     #1 free  0x07a40000+0xbd000 type=0x8000 prot=0x0 tid=009c 15 ms ago  <== the fault is inside', '\n'.join(out[:5]))
            last = [l for l in out if l.startswith('[x86-fault]   WoW64')][2]
            rows = out[out.index(last) + 1:out.index(last) + 65]
            check('the ring keeps the last 64 of 72, oldest first, and marks a fault just past an entry\'s end',
                  last.endswith('(72 in all, the last 64, guest addresses):') and rows[0].startswith('[x86-fault]     #8 alloc 0x10060000+0x1000')
                  and rows[-1].startswith('[x86-fault]     #71 alloc 0x10450000+0x1000') and len(rows) == 64, '\n'.join(rows[:2] + rows[-2:]))
            req_rows = out[out.index([l for l in out if l.startswith('[x86-fault]   WoW64')][3]) + 1:]
            check('round 630 (O3 S15): a request placed elsewhere shows req= (host or guest form), a request placed where asked and none show nothing',
                  any(l.startswith('[x86-fault]     #72 alloc 0x062c0000+0x180000 type=0x3000 prot=0x40 tid=009c 0 ms ago req=0x262c0000  <== the fault is inside') for l in req_rows)
                  and any(l.startswith('[x86-fault]     #73 alloc 0x062c0000+0x180000 type=0x3000 prot=0x40 tid=009c 0 ms ago req=0x262c0000') for l in req_rows)
                  and any(l == '[x86-fault]     #74 alloc 0x06500000+0x10000 type=0x40000 prot=0x20 tid=009c 0 ms ago' for l in req_rows)
                  and not any('req=' in l for l in out if ' 0x1' in l and '#7' not in l), '\n'.join(req_rows[-4:]))
            check('a process without a 4 GB window (64-bit) adds nothing', out[-1].endswith('#74 alloc 0x06500000+0x10000 type=0x40000 prot=0x20 tid=009c 0 ms ago')
                  and '(75 in all' in [l for l in out if l.startswith('[x86-fault]   WoW64')][-1], '\n'.join(out[-3:]))

print('PASS: [x86-fault]' if ok else 'FAILED: [x86-fault]')
sys.exit(0 if ok else 1)
