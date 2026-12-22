#!/usr/bin/env python3
"""The aux-IAT heal (build/ntdll-unix/virtual_ios.c); no Wine runs.

Compiles the production ios_jit_heal_aux_iat and ios_jit_translate_addr_for_owner
against a model of the JIT pool built from the shipped ARM64EC kernel32.dll and
ntdll.dll: both images are laid out by RVA as PE mappings and as pool copies,
the pool is one memfd mapped twice (a read-only RX view and the RW alias, so a
write through the wrong view faults), kernel32's copy holds its linker import
stubs and AuxiliaryIAT, and its main IAT slots hold ntdll's x64 fast-forward
thunks as the loader leaves them (ml943). Checks:
  - kernel32!timeGetTime's two calls fault at
    ntdll!RtlQueryPerformanceCounter / RtlQueryPerformanceFrequency: each
    heal stores exactly the redirect's copy address in the stub's
    AuxiliaryIAT slot, through the RW view only (the call sites, stubs, slots
    and thunks are read from the shipped images' exports, imports and code);
  - a slot already healed, or holding anything but the continuation, is left;
  - a copy shared with another process, a thread of another process, a main
    IAT value that does not decode to the faulting pc, a call that is not a
    BL, a redirect target other than the process's own copy: nothing written;
  - MADEIRA_AUX_IAT_HEAL=0 writes nothing;
  - build 665: a child process (its own kernel32 copy, no owner, mapped by it alone; its own ntdll copy) heals to
    its own ntdll copy; never to another process's copy, not with MADEIRA_AUX_IAT_HEAL_CHILD=0 and not with
    MADEIRA_IMAGE_RELOAD=0 (an unloaded copy may then be adopted by another process);
and textually that the exec-fault handler calls it with lr and the faulting
thread's PEB before it redirects pc.
Needs python3 and a C compiler (CC, default cc).
"""
from pathlib import Path
import os
import struct
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
virtual = (root / 'build/ntdll-unix/virtual_ios.c').read_text()
signal = (root / 'build/ntdll-unix/signal_arm64_ios.c').read_text()
k32 = (root / 'app/Madeira/arm64ec-windows/kernel32.dll').read_bytes()
ntd = (root / 'app/Madeira/arm64ec-windows/ntdll.dll').read_bytes()


def layout(pe):
    """The image as mapped (sections at their RVAs), its size and section table."""
    off = struct.unpack_from('<I', pe, 0x3c)[0]
    opt = off + 24
    nsec = struct.unpack_from('<H', pe, off + 6)[0]
    secs_at = opt + struct.unpack_from('<H', pe, off + 20)[0]
    size = struct.unpack_from('<I', pe, opt + 56)[0]
    hdr = struct.unpack_from('<I', pe, opt + 60)[0]
    image = bytearray(size)
    image[:hdr] = pe[:hdr]
    text = (0, 0)
    for i in range(nsec):
        name = pe[secs_at + i * 40:secs_at + i * 40 + 8].rstrip(b'\0')
        vsize, va, rsize, raw = struct.unpack_from('<IIII', pe, secs_at + i * 40 + 8)
        image[va:va + min(rsize, vsize or rsize)] = pe[raw:raw + min(rsize, vsize or rsize)]
        if name == b'.text':
            text = (va, vsize)
    return image, size, text


k32_img, k32_size, k32_text = layout(k32)
ntd_img, ntd_size, ntd_text = layout(ntd)

def ddir(img, n):
    off = struct.unpack_from('<I', img, 0x3c)[0]
    return struct.unpack_from('<II', img, off + 24 + 112 + 8 * n)


def cstr(img, rva):
    return bytes(img[rva:img.index(b'\0', rva)]).decode()


def exports(img):
    """name -> RVA of an image's exports"""
    rva, _ = ddir(img, 0)
    n_names, funcs, names, ords = struct.unpack_from('<IIII', img, rva + 24)
    out = {}
    for i in range(n_names):
        o = struct.unpack_from('<H', img, ords + 2 * i)[0]
        out[cstr(img, struct.unpack_from('<I', img, names + 4 * i)[0])] = struct.unpack_from('<I', img, funcs + 4 * o)[0]
    return out


def iat_slot(img, dll, name):
    """the RVA of the main IAT slot of an import by name"""
    rva, _ = ddir(img, 1)
    while True:
        olt, _, _, dll_name, ft = struct.unpack_from('<IIIII', img, rva)
        assert ft, f'{dll}!{name} is not imported'
        if cstr(img, dll_name).lower() == dll:
            i = 0
            while (e := struct.unpack_from('<Q', img, (olt or ft) + 8 * i)[0]):
                if not e >> 63 and cstr(img, (e & 0x7fffffff) + 2) == name:
                    return ft + 8 * i
                i += 1
        rva += 20


FFS = bytes.fromhex('488bc448895820555de9')   # the x64 fast-forward thunk: mov rax,rsp; mov [rax+20h],rbx; push rbp; pop rbp; jmp rel32


def ffs_target(img, rva):
    assert img[rva:rva + 10] == FFS, f'x64 fast-forward thunk at {rva:#x}'
    return rva + 14 + struct.unpack_from('<i', img, rva + 10)[0]


def adrp_page(pc, insn):
    imm = (((insn >> 5) & 0x7FFFF) << 2) | ((insn >> 29) & 3)
    return (pc & ~0xFFF) + ((imm ^ (1 << 20)) - (1 << 20) << 12)


def bl_target(pc, insn):
    return pc + (((insn & 0x3ffffff) ^ 0x2000000) - 0x2000000) * 4 if insn >> 26 == 0x25 else None


# what the fixture relies on, read from the shipped files: ntdll's exports are x64 fast-forward thunks to the EC code;
# kernel32 imports kernelbase!QueryPerformanceCounter / QueryPerformanceFrequency (forwarded to ntdll), and
# timeGetTime calls each through a linker import stub whose AuxiliaryIAT slot holds the stub's continuation
words = lambda img, rva, n: struct.unpack_from('<%dI' % n, img, rva)
ntd_exports, k32_exports = exports(ntd_img), exports(k32_img)
time_get_time = ffs_target(k32_img, k32_exports['timeGetTime'])
fixture = {}
for key, name in (('QPC', 'QueryPerformanceCounter'), ('QPF', 'QueryPerformanceFrequency')):
    ffs = ntd_exports['Rtl' + name]
    main_slot = iat_slot(k32_img, 'kernelbase.dll', name)
    stubs = []
    for pc in range(k32_text[0], k32_text[0] + k32_text[1] - 20, 4):
        s0, s1, s2, c0, c1 = words(k32_img, pc, 5)
        if ((s0 & 0x9F00001F) == 0x90000010 and (s1 & 0xFFC003FF) == 0xF9400210 and s2 == 0xD61F0200
                and (c0 & 0x9F00001F) == 0x9000000B and (c1 & 0xFFC003FF) == 0xF940016B
                and adrp_page(pc + 12, c0) + ((c1 >> 10) & 0xFFF) * 8 == main_slot):
            stubs.append((pc, adrp_page(pc, s0) + ((s1 >> 10) & 0xFFF) * 8))
    assert len(stubs) == 1, f'one import stub for {name}: {stubs}'
    stub, aux_slot = stubs[0]
    calls = [pc for pc in range(time_get_time, time_get_time + 0x100, 4) if bl_target(pc, words(k32_img, pc, 1)[0]) == stub]
    assert calls, f'timeGetTime calls {name} through its stub'
    fixture.update({'FFS_' + key: ffs, 'FN_' + key: ffs_target(ntd_img, ffs), 'MAIN_' + key: main_slot,
                    'CONT_' + key: stub + 12, 'AUX_' + key: aux_slot, 'CALL_' + key: calls[0]})
assert bl_target(fixture['CALL_QPC'] - 4, words(k32_img, fixture['CALL_QPC'] - 4, 1)[0]) is None, \
    'the instruction before the QueryPerformanceCounter call is not a BL'
print('fixture: ' + ', '.join('%s %#x' % kv for kv in sorted(fixture.items())))

begin = virtual.index('/* madeira-bcd: aux-IAT heal (begin).')
heal = virtual[begin:virtual.index('/* madeira-bcd: aux-IAT heal (end) */', begin)]
struct_def = virtual[virtual.index('struct ios_jit_mapping {'):]
struct_def = struct_def[:struct_def.index('};') + 2]
translate = virtual[virtual.index('void *ios_jit_translate_addr_for_owner(void *addr, void *owner_peb)'):]
translate = translate[:translate.index('\n}\n') + 3]

harness = r'''
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#define IOS_JIT_MAX_CODE_RANGES 96
#define dprintf(fd, ...) fprintf(stderr, __VA_ARGS__)
''' + struct_def + r'''
static struct ios_jit_mapping ios_jit_mappings[8];
static int ios_jit_mapping_count;
static void *ios_jit_rx_base_global, *ios_jit_rw_base_global;
static size_t ios_jit_pool_size_global;
#ifdef __APPLE__
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <fcntl.h>
/* the production reader itself: fault-safe mach_vm_read_overwrite */
static int ios_safe_read64( uint64_t addr, uint64_t *out )
{
    mach_vm_size_t got = 0;
    if (addr < 0x1000 || (addr & 7)) return -1;
    return mach_vm_read_overwrite( mach_task_self(), addr, 8, (mach_vm_address_t)(uintptr_t)out, &got ) == KERN_SUCCESS && got == 8 ? 0 : -1;
}
static int memfd_create( const char *name, unsigned flags )   /* an anonymous temp file (in TMPDIR, already unlinked) stands in for the memfd */
{
    FILE *f = tmpfile();
    (void)name; (void)flags;
    return f ? dup( fileno( f ) ) : -1;
}
#ifndef MAP_FIXED_NOREPLACE
#define MAP_FIXED_NOREPLACE 0   /* macOS has no such flag: the address is a hint and main() compares what it got */
#endif
#else
#include <sys/uio.h>
/* fault-safe like the production mach_vm_read_overwrite reader */
static int ios_safe_read64( uint64_t addr, uint64_t *out )
{
    struct iovec l = { out, 8 }, r = { (void *)(uintptr_t)addr, 8 };
    if (addr < 0x1000 || (addr & 7)) return -1;
    return process_vm_readv( getpid(), &l, 1, &r, 1, 0 ) == 8 ? 0 : -1;
}
#endif
''' + translate + heal + r'''
static int reload_mode = 1;
static int ios_image_reload_mode(void) { return reload_mode; }   /* production: MADEIRA_IMAGE_RELOAD, default 1 */
#define POOL_SIZE 0x400000ul
static unsigned char *rx_view, *rw_view;
#define K32_COPY ((uintptr_t)rx_view + 0x10000)
#define NTD_COPY ((uintptr_t)rx_view + 0x10000 + K32_SIZE_ALIGNED)
#define PEB_A ((void *)0x1000a000)
#define PEB_B ((void *)0x1000b000)
static int fails;
#define CHECK(c) do { if (!(c)) { fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)
static uint64_t rd64( uintptr_t a ) { uint64_t v; memcpy( &v, (void *)a, 8 ); return v; }
static void wr64_rw( uintptr_t rx_addr, uint64_t v ) { memcpy( rw_view + (rx_addr - (uintptr_t)rx_view), &v, 8 ); }

static void reset( unsigned char *k32, unsigned char *ntd, int heal_ok )
{
    /* copies = the images as laid out, slots as the loader and iat-sync leave them */
    memcpy( rw_view + 0x10000, k32, K32_SIZE );
    memcpy( rw_view + 0x10000 + K32_SIZE_ALIGNED, ntd, NTD_SIZE );
    wr64_rw( K32_COPY + AUX_QPC, K32_COPY + CONT_QPC );     /* aux: the continuation (copy address) */
    wr64_rw( K32_COPY + AUX_QPF, PE_K32 + CONT_QPF );       /* aux: the continuation (PE address) */
    wr64_rw( K32_COPY + MAIN_QPC, PE_NTD + FFS_QPC );       /* main IAT: x64 FFS of RtlQueryPerformanceCounter */
    wr64_rw( K32_COPY + MAIN_QPF, PE_NTD + FFS_QPF );       /* main IAT: x64 FFS of RtlQueryPerformanceFrequency */
    ios_jit_mapping_count = 2;
    memset( ios_jit_mappings, 0, sizeof(ios_jit_mappings) );
    ios_jit_mappings[0].pe_base = (void *)PE_K32; ios_jit_mappings[0].jit_base = (void *)K32_COPY;
    ios_jit_mappings[0].size = K32_SIZE; ios_jit_mappings[0].text_offset = K32_TEXT; ios_jit_mappings[0].text_size = K32_TEXT_SIZE;
    ios_jit_mappings[0].map_peb = PEB_A;
    ios_jit_mappings[1].pe_base = (void *)PE_NTD; ios_jit_mappings[1].jit_base = (void *)NTD_COPY;
    ios_jit_mappings[1].size = NTD_SIZE; ios_jit_mappings[1].text_offset = NTD_TEXT; ios_jit_mappings[1].text_size = NTD_TEXT_SIZE;
    ios_jit_mappings[1].map_peb = PEB_A;
    (void)heal_ok;
}

int main( int argc, char **argv )
{
    unsigned char *k32 = malloc( K32_SIZE ), *ntd = malloc( NTD_SIZE );
    FILE *f;
    int fd = memfd_create( "pool", 0 );
    uintptr_t qpc = PE_NTD + FN_QPC, qpf = PE_NTD + FN_QPF;
    if (fd < 0 || ftruncate( fd, POOL_SIZE )) return 2;
    rw_view = mmap( NULL, POOL_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0 );
    rx_view = mmap( NULL, POOL_SIZE, PROT_READ, MAP_SHARED, fd, 0 );   /* writes through it fault */
    if (rw_view == MAP_FAILED || rx_view == MAP_FAILED) return 2;
    ios_jit_rx_base_global = rx_view; ios_jit_rw_base_global = rw_view; ios_jit_pool_size_global = POOL_SIZE;
    f = fopen( argv[1], "rb" ); if (!f || fread( k32, 1, K32_SIZE, f ) != K32_SIZE) return 2; fclose( f );
    f = fopen( argv[2], "rb" ); if (!f || fread( ntd, 1, NTD_SIZE, f ) != NTD_SIZE) return 2; fclose( f );
    /* the PE "mappings": the same bytes at the PE addresses the fixture uses */
    if (mmap( (void *)PE_K32, K32_SIZE_ALIGNED, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0 ) != (void *)PE_K32) return 2;
    if (mmap( (void *)PE_NTD, NTD_SIZE_ALIGNED, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0 ) != (void *)PE_NTD) return 2;
    memcpy( (void *)PE_K32, k32, K32_SIZE ); memcpy( (void *)PE_NTD, ntd, NTD_SIZE );

    if (argc > 3 && !strcmp( argv[3], "child-off" ))   /* MADEIRA_AUX_IAT_HEAL_CHILD=0 run */
    {
        reset( k32, ntd, 1 );
        ios_jit_mappings[1].map_peb = PEB_B;                          /* the parent's ntdll copy */
        memcpy( rw_view + (NTD_COPY + NTD_SIZE_ALIGNED - (uintptr_t)rx_view), ntd, NTD_SIZE );
        ios_jit_mappings[2] = ios_jit_mappings[1]; ios_jit_mappings[2].owner_peb = PEB_A; ios_jit_mappings[2].map_peb = PEB_A;
        ios_jit_mappings[2].jit_base = (void *)(NTD_COPY + NTD_SIZE_ALIGNED); ios_jit_mapping_count = 3;
        CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + NTD_SIZE_ALIGNED + FN_QPC ) );
        CHECK( rd64( K32_COPY + AUX_QPC ) == K32_COPY + CONT_QPC );
        if (!fails) puts( "PASS: MADEIRA_AUX_IAT_HEAL_CHILD=0 leaves a child's slot (shared targets only, as before build 665)" );
        return fails != 0;
    }
    if (argc > 3)   /* MADEIRA_AUX_IAT_HEAL=0 run */
    {
        reset( k32, ntd, 0 );
        CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) );
        CHECK( rd64( K32_COPY + AUX_QPC ) == K32_COPY + CONT_QPC );
        if (!fails) puts( "PASS: MADEIRA_AUX_IAT_HEAL=0 leaves the slot" );
        return fails != 0;
    }

    reset( k32, ntd, 1 );
    CHECK( (uintptr_t)ios_jit_translate_addr_for_owner( (void *)qpc, PEB_A ) == NTD_COPY + FN_QPC );
    CHECK( ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) == 1 );
    CHECK( rd64( K32_COPY + AUX_QPC ) == NTD_COPY + FN_QPC );
    CHECK( ios_jit_heal_aux_iat( qpf, K32_COPY + CALL_QPF + 4, PEB_A, NTD_COPY + FN_QPF ) == 1 );
    CHECK( rd64( K32_COPY + AUX_QPF ) == NTD_COPY + FN_QPF );
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) );   /* healed already */
    CHECK( rd64( K32_COPY + AUX_QPC ) == NTD_COPY + FN_QPC );

    reset( k32, ntd, 1 );                                                                   /* another process's thread */
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_B, NTD_COPY + FN_QPC ) );
    reset( k32, ntd, 1 );                                                                   /* the image has a second copy */
    ios_jit_mappings[2] = ios_jit_mappings[0]; ios_jit_mappings[2].owner_peb = PEB_B;
    ios_jit_mappings[2].jit_base = (void *)(NTD_COPY + NTD_SIZE_ALIGNED); ios_jit_mapping_count = 3;
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) );
    reset( k32, ntd, 1 );                                                                   /* an owned copy of this process */
    ios_jit_mappings[0].owner_peb = PEB_A; ios_jit_mappings[0].map_peb = NULL;
    CHECK( ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) == 1 );
    reset( k32, ntd, 1 );                                                                   /* main IAT decodes elsewhere */
    CHECK( !ios_jit_heal_aux_iat( qpc + 4, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC + 4 ) );
    CHECK( rd64( K32_COPY + AUX_QPC ) == K32_COPY + CONT_QPC );
    reset( k32, ntd, 1 );                                                                   /* main IAT holds the target itself */
    wr64_rw( K32_COPY + MAIN_QPC, qpc );
    CHECK( ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) == 1 );
    reset( k32, ntd, 1 );                                                                   /* slot holds something else */
    wr64_rw( K32_COPY + AUX_QPC, NTD_COPY + 0x12340 );
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) );
    CHECK( rd64( K32_COPY + AUX_QPC ) == NTD_COPY + 0x12340 );
    reset( k32, ntd, 1 );                                                                   /* lr - 4 is not a BL */
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC, PEB_A, NTD_COPY + FN_QPC ) );
    reset( k32, ntd, 1 );                                                                   /* redirect target is not the process's copy */
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC + 4 ) );
    CHECK( rd64( K32_COPY + AUX_QPC ) == K32_COPY + CONT_QPC );
    reset( k32, ntd, 1 );                                                                   /* a stale entry still claims the copy range */
    ios_jit_mappings[2] = ios_jit_mappings[0]; ios_jit_mappings[2].pe_base = (void *)(PE_NTD + NTD_SIZE_ALIGNED * 4);
    ios_jit_mapping_count = 3;
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) );
    reset( k32, ntd, 1 );                                                                   /* the caller's image is gone (unmapped PE) */
    ios_jit_mappings[0].pe_base = (void *)(PE_NTD + NTD_SIZE_ALIGNED * 4);
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) );
    CHECK( rd64( K32_COPY + AUX_QPC ) == K32_COPY + CONT_QPC );
    reset( k32, ntd, 1 );                                                                   /* main slot outside the IAT directory */
    {
        unsigned char *pe = (unsigned char *)PE_K32;
        uint32_t lf; memcpy( &lf, pe + 0x3c, 4 );
        uint32_t save; memcpy( &save, pe + lf + 24 + 112 + 8 * 12, 4 );
        uint32_t moved = save + 0x2000; memcpy( pe + lf + 24 + 112 + 8 * 12, &moved, 4 );
        CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) );
        memcpy( pe + lf + 24 + 112 + 8 * 12, &save, 4 );
    }
    /* build 665: a child process. Its kernel32 copy has no owner and is mapped by it alone (map_peb = PEB_A); ntdll has
     * the parent's shared copy and the child's own (owner PEB_A), which is where the redirect sends the child */
    memcpy( rw_view + (NTD_COPY + NTD_SIZE_ALIGNED - (uintptr_t)rx_view), ntd, NTD_SIZE );
    #define CHILD_NTD (NTD_COPY + NTD_SIZE_ALIGNED)
    #define CHILD_SETUP() do { reset( k32, ntd, 1 ); ios_jit_mappings[1].map_peb = PEB_B; \
        memcpy( rw_view + (CHILD_NTD - (uintptr_t)rx_view), ntd, NTD_SIZE ); \
        ios_jit_mappings[2] = ios_jit_mappings[1]; ios_jit_mappings[2].owner_peb = PEB_A; ios_jit_mappings[2].map_peb = PEB_A; \
        ios_jit_mappings[2].jit_base = (void *)CHILD_NTD; ios_jit_mapping_count = 3; } while (0)
    CHILD_SETUP();
    CHECK( (uintptr_t)ios_jit_translate_addr_for_owner( (void *)qpc, PEB_A ) == CHILD_NTD + FN_QPC );
    CHECK( ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, CHILD_NTD + FN_QPC ) == 1 );   /* its own ntdll copy */
    CHECK( rd64( K32_COPY + AUX_QPC ) == CHILD_NTD + FN_QPC );
    CHECK( ios_jit_heal_aux_iat( qpf, K32_COPY + CALL_QPF + 4, PEB_A, CHILD_NTD + FN_QPF ) == 1 );
    CHECK( rd64( K32_COPY + AUX_QPF ) == CHILD_NTD + FN_QPF );
    CHILD_SETUP();                                                                          /* the parent's copy is not where it goes */
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) );
    CHECK( rd64( K32_COPY + AUX_QPC ) == K32_COPY + CONT_QPC );
    CHILD_SETUP();                                                                          /* another child's thread */
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_B, CHILD_NTD + FN_QPC ) );
    CHILD_SETUP();                                                                          /* only another process's ntdll copy */
    ios_jit_mappings[1] = ios_jit_mappings[2]; ios_jit_mappings[1].owner_peb = PEB_B; ios_jit_mappings[1].map_peb = PEB_B;
    ios_jit_mapping_count = 2;
    CHECK( (uintptr_t)ios_jit_translate_addr_for_owner( (void *)qpc, PEB_A ) == CHILD_NTD + FN_QPC );   /* ml454's any-live */
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, CHILD_NTD + FN_QPC ) );
    CHECK( rd64( K32_COPY + AUX_QPC ) == K32_COPY + CONT_QPC );
    CHILD_SETUP(); reload_mode = 0;                                                         /* MADEIRA_IMAGE_RELOAD=0 */
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, CHILD_NTD + FN_QPC ) );
    CHECK( rd64( K32_COPY + AUX_QPC ) == K32_COPY + CONT_QPC );
    reload_mode = 2;
    CHECK( ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, CHILD_NTD + FN_QPC ) == 1 );   /* mode 2: always a new copy */
    reload_mode = 1;
    CHILD_SETUP(); ios_jit_mappings[0].map_peb = PEB_B;                                     /* the kernel32 copy is another process's */
    CHECK( !ios_jit_heal_aux_iat( qpc, K32_COPY + CALL_QPC + 4, PEB_A, CHILD_NTD + FN_QPC ) );
    reset( k32, ntd, 1 );                                                                   /* lr outside the pool */
    CHECK( !ios_jit_heal_aux_iat( qpc, PE_K32 + CALL_QPC + 4, PEB_A, NTD_COPY + FN_QPC ) );
    if (!fails) puts( "PASS: timeGetTime's QPC/QPF stubs healed to the process's ntdll copy through the RW view, a child's "
                      "to its own copy (build 665); shared or foreign copies, other targets, other slot values and non-BL calls left alone" );
    return fails != 0;
}
'''

def align(x):
    return (x + 0xffff) & ~0xffff


defs = {
    'K32_SIZE': k32_size, 'K32_SIZE_ALIGNED': align(k32_size), 'K32_TEXT': k32_text[0], 'K32_TEXT_SIZE': k32_text[1],
    'NTD_SIZE': ntd_size, 'NTD_SIZE_ALIGNED': align(ntd_size), 'NTD_TEXT': ntd_text[0], 'NTD_TEXT_SIZE': ntd_text[1],
    'PE_K32': 0x7e3c900000, 'PE_NTD': 0x7e42a00000, **fixture,
}
assert 0x10000 + defs['K32_SIZE_ALIGNED'] + 2 * defs['NTD_SIZE_ALIGNED'] <= 0x400000

def run_aux(cmd, **kw):
    """Run the compiled model. Exit 2 with no output is the hinted PE mapping refused: arm64 macOS 27 (the M5 Max, build 672)
    puts a ~12 GB PROT_NONE reservation at a random address near 0x7b00000000-0x7f00000000 in every process, over the fixture's
    PE addresses about 1 run in 5. A new process gets a new place, so that case alone is run again (at most 8 times); every
    other exit, and a 2 that keeps coming, is reported as before."""
    for _ in range(8):
        r = subprocess.run(cmd, **kw)
        if not (r.returncode == 2 and not r.stdout.strip()):
            return r
    return r

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / 'k32.img').write_bytes(bytes(k32_img))
    (tmp / 'ntd.img').write_bytes(bytes(ntd_img))
    c = tmp / 'aux.c'
    c.write_text(harness)
    exe = tmp / 'aux'
    cmd = [os.environ.get('CC', 'cc'), '-O1', '-g', '-std=gnu11', '-Wall', '-Werror', '-Wno-unused-function',
           '-fsanitize=undefined', str(c), '-o', str(exe)]
    cmd[1:1] = ['-D%s=0x%xul' % (k, v) for k, v in defs.items()]
    subprocess.run(cmd, check=True)
    out = run_aux([str(exe), str(tmp / 'k32.img'), str(tmp / 'ntd.img')], capture_output=True, text=True)
    print(out.stdout.strip()); print(out.stderr.strip()) if out.returncode else None
    assert out.returncode == 0, 'heal model failed'
    env = dict(os.environ, MADEIRA_AUX_IAT_HEAL='0')
    out = run_aux([str(exe), str(tmp / 'k32.img'), str(tmp / 'ntd.img'), 'off'], capture_output=True, text=True, env=env)
    print(out.stdout.strip()); print(out.stderr.strip()) if out.returncode else None
    assert out.returncode == 0, 'switch-off run failed'
    env = dict(os.environ, MADEIRA_AUX_IAT_HEAL_CHILD='0')
    env.pop('MADEIRA_AUX_IAT_HEAL', None)
    out = run_aux([str(exe), str(tmp / 'k32.img'), str(tmp / 'ntd.img'), 'child-off'], capture_output=True, text=True, env=env)
    print(out.stdout.strip()); print(out.stderr.strip()) if out.returncode else None
    assert out.returncode == 0, 'child switch-off run failed'

block = signal[signal.index('/* madeira-bcd: an EC import stub that reached this'):]
block = block[:block.index('handled = 1;')]
assert 'ios_jit_heal_aux_iat( (uintptr_t)fault_pc,' in block
assert '(uintptr_t)__darwin_arm_thread_state64_get_lr(state),' in block
assert 'fault_owner_peb, (uintptr_t)jit_pc );' in block
assert block.index('ios_jit_heal_aux_iat(') < block.index('__darwin_arm_thread_state64_set_pc_fptr(state, jit_pc);'), \
    'healed before pc is redirected (lr is still the caller)'
print('PASS: the exec-fault redirect heals with the caller lr and the faulting thread\'s PEB before it moves pc')
