#!/usr/bin/env python3
"""FidelityFX frame-generation experiments: fi-setup-zero, fi-field-check,
fi-nan-clean; and mip0-full, the fix they led to.

Horizon Forbidden West's FSR 3 generated frames carry black 16x16 squares on an
8-pixel lattice: one NaN texel of FSR's optical-flow motion-vector field
(R32_UINT, priority bits | a half-float vector) blacks out its 2x2 bilinear
footprint. fi-setup-zero zero-fills the R32 UAV textures of FSR's Setup pass
before it runs, and fi-field-check reads those fields back around FSR's dispatches and logs texels
whose low half is a NaN/Inf half-float.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
pe = (root / 'madeira-d3d12/src/pe/madeira_d3d12.c').read_text()
ok = True


def check(what, cond):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what)
    ok &= bool(cond)


def body(sig):
    """A function's text, braces matched outside strings, characters and comments."""
    start = pe.index(sig)
    while pe.index(';', start) < pe.index('{', start):
        start = pe.index(sig, start + 1)
    i, depth, quote = pe.index('{', start), 0, None
    while i < len(pe):
        ch = pe[i]
        if quote:
            if ch == '\\':
                i += 2
                continue
            if ch == quote:
                quote = None
        elif pe.startswith('/*', i):
            i = pe.index('*/', i) + 2
            continue
        elif pe.startswith('//', i):
            i = pe.index('\n', i)
            continue
        elif ch in '"\'':
            quote = ch
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return pe[start:i + 1]
        i += 1
    raise ValueError(sig)


metal = (root / 'madeira-d3d12/src/pe/mad_kernels.metal').read_text()
kn = metal[metal.index('#ifndef MAD_NO_NAN_CLEAN'):]
kn = kn[:kn.index('#endif') + len('#endif')]
mips = body('static const D3D12_RESOURCE_DESC *mad_desc_mips(const D3D12_RESOURCE_DESC *in, D3D12_RESOURCE_DESC *tmp)')

harness = r'''
#include <stdio.h>
#include <string.h>
#include <stdint.h>
typedef uint32_t UINT32; typedef unsigned UINT; typedef uint64_t UINT64;
struct mad_resource { UINT width, height; };
@COUNT@
@SETUP@
static int fails;
#define T(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)
int main(void) {
    UINT32 px[4 * 3]; struct mad_ffc_counts k; UINT64 s0;
    struct mad_resource a = { 824, 376 }, b = { 824, 376 }, c = { 824, 376 }, d = { 824, 376 }, e = { 176, 81 };
    struct mad_resource *t4[4] = { &a, &b, &c, &d }, *t5[5] = { &a, &b, &c, &d, &e };
    memset(px, 0, sizeof px);
    mad_ffc_count(px, 4, 3, &k); s0 = k.sum;
    T(k.nz == 0 && k.nan == 0 && k.inf == 0 && k.nex == 0 && k.ex[0] == 0);
    px[1 * 4 + 2] = 0x80007e01u;   /* a primary entry whose vector component is NaN */
    px[2 * 4 + 3] = 0xffffffffu;   /* -NaN in the low half */
    px[0 * 4 + 1] = 0x80007c00u;   /* +Inf */
    px[0 * 4 + 0] = 0x7fff3c00u;   /* 1.0 under priority bits: valid */
    px[2 * 4 + 0] = 0x7c000000u;   /* the pattern in the HIGH half only: valid */
    mad_ffc_count(px, 4, 3, &k);
    T(k.nz == 5 && k.nan == 2 && k.inf == 1);
    T(k.bx0 == 2 && k.by0 == 1 && k.bx1 == 3 && k.by1 == 2);
    T(k.nex == 2 && strstr(k.ex, "(2,1)=80007e01") && strstr(k.ex, "(3,2)=ffffffff"));
    T(k.sum != s0);
    T(mad_ffx_setup_like(t4, 4) == 1);
    T(mad_ffx_setup_like(t4, 3) == 0);
    T(mad_ffx_setup_like(t5, 5) == 0);
    printf(fails ? "harness FAILED\n" : "harness ok\n");
    return fails != 0;
}
'''


def cut(start, end):
    i = pe.index(start)
    return pe[i:pe.index(end, i) + len(end)]


count_src = cut('struct mad_ffc_counts {', '};') + '\n' + body('static void mad_ffc_count(const UINT32 *px, UINT w, UINT h, struct mad_ffc_counts *o)')
setup_src = body('static int mad_ffx_setup_like(struct mad_resource *const *t, unsigned n)')
cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
if not cc:
    print('note: no C compiler; the harness did not run')
else:
    with tempfile.TemporaryDirectory(prefix='madeira-ffx-') as tmp:
        src = Path(tmp) / 'ffx.c'
        exe = Path(tmp) / 'ffx'
        src.write_text(harness.replace('@COUNT@', count_src).replace('@SETUP@', setup_src))
        b = subprocess.run([cc, '-std=gnu11', '-Wall', '-Wno-unused-function', str(src), '-o', str(exe)],
                           capture_output=True, text=True)
        check('harness compiles', b.returncode == 0)
        if b.returncode != 0:
            print(b.stderr[-2000:])
        else:
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            print(run.stdout.rstrip())
            check('the NaN-half census and the Setup-like rule behave', run.returncode == 0)


lo_line = [l.strip() for l in kn.splitlines() if l.strip().startswith('bool lo = ')]
hi_line = [l.strip() for l in kn.splitlines() if l.strip().startswith('bool hi = ')]
harness2 = r"""
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>
typedef unsigned uint; typedef uint32_t UINT32; typedef unsigned UINT; typedef uint64_t UINT64; typedef uint16_t UINT16;
typedef enum { D3D12_RESOURCE_DIMENSION_UNKNOWN = 0, D3D12_RESOURCE_DIMENSION_BUFFER = 1, D3D12_RESOURCE_DIMENSION_TEXTURE1D = 2,
               D3D12_RESOURCE_DIMENSION_TEXTURE2D = 3, D3D12_RESOURCE_DIMENSION_TEXTURE3D = 4 } D3D12_RESOURCE_DIMENSION;
typedef struct { UINT Count, Quality; } DXGI_SAMPLE_DESC;
typedef struct { D3D12_RESOURCE_DIMENSION Dimension; UINT64 Alignment, Width; UINT Height; UINT16 DepthOrArraySize, MipLevels;
                 UINT Format; DXGI_SAMPLE_DESC SampleDesc; UINT Layout, Flags; } D3D12_RESOURCE_DESC;
static long long cfg_val;
static long long mad_cfg_int_pe(const char *k, long long d) { (void)d; return strcmp(k, "mip0-full") ? -1 : cfg_val; }
@MIPS@
static int clean(uint v, uint mode) { struct { uint mode; } p = { mode }; @LO@ @HI@ return lo || hi; }
static int fails;
#define T(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)
static D3D12_RESOURCE_DESC tex(D3D12_RESOURCE_DIMENSION dim, UINT64 w, UINT h, UINT16 d, UINT16 mips, UINT samples) {
    D3D12_RESOURCE_DESC r; memset(&r, 0, sizeof r);
    r.Dimension = dim; r.Width = w; r.Height = h; r.DepthOrArraySize = d; r.MipLevels = mips; r.SampleDesc.Count = samples; return r;
}
int main(void) {
    D3D12_RESOURCE_DESC tmp, a = tex(D3D12_RESOURCE_DIMENSION_TEXTURE2D, 704, 324, 1, 0, 1);
    const D3D12_RESOURCE_DESC *o;
    /* the census' NaN texels of build 531 (float32 colour in a vector field) and FSR's own entries */
    T(clean(0x3dfd7d7eu, 1) && clean(0x3e3c7c7cu, 1) && clean(0x3f1dfdfdu, 1) && clean(0x3c7cfcfeu, 1));
    T(clean(0x80007c00u, 1) && clean(0x0000fc00u, 1));        /* +Inf, -Inf vector halves */
    T(!clean(0x80003c00u, 1) && !clean(0x7fff3c00u, 1) && !clean(0u, 1) && !clean(0x3e7e7b80u, 1));
    T(!clean(0x7c000000u, 1) && clean(0x7c000000u, 2) && clean(0xfc003c00u, 2) && !clean(0x80003c00u, 2));
    /* full chains: 1 + floor(log2(largest dimension)); MSAA one level; off = untouched */
    cfg_val = 0; g_mip0_full = -1;
    T(mad_desc_mips(&a, &tmp) == &a);
    cfg_val = 1; g_mip0_full = -1;
    o = mad_desc_mips(&a, &tmp); T(o == &tmp && tmp.MipLevels == 10 && tmp.Width == 704 && tmp.Height == 324);
    a = tex(D3D12_RESOURCE_DIMENSION_TEXTURE2D, 1408, 648, 1, 0, 1); o = mad_desc_mips(&a, &tmp); T(o->MipLevels == 11);
    a = tex(D3D12_RESOURCE_DIMENSION_TEXTURE2D, 1, 1, 1, 0, 1); o = mad_desc_mips(&a, &tmp); T(o->MipLevels == 1);
    a = tex(D3D12_RESOURCE_DIMENSION_TEXTURE2D, 300, 1000, 6, 0, 1); o = mad_desc_mips(&a, &tmp); T(o->MipLevels == 10);
    a = tex(D3D12_RESOURCE_DIMENSION_TEXTURE1D, 1024, 1, 1, 0, 1); o = mad_desc_mips(&a, &tmp); T(o->MipLevels == 11);
    a = tex(D3D12_RESOURCE_DIMENSION_TEXTURE3D, 64, 32, 128, 0, 1); o = mad_desc_mips(&a, &tmp); T(o->MipLevels == 8);
    a = tex(D3D12_RESOURCE_DIMENSION_TEXTURE2D, 1920, 1080, 1, 0, 4); o = mad_desc_mips(&a, &tmp); T(o->MipLevels == 1);
    a = tex(D3D12_RESOURCE_DIMENSION_TEXTURE2D, 1920, 1080, 1, 5, 1); T(mad_desc_mips(&a, &tmp) == &a);
    a = tex(D3D12_RESOURCE_DIMENSION_BUFFER, 65536, 1, 1, 0, 1); T(mad_desc_mips(&a, &tmp) == &a);
    printf(fails ? "harness 2 FAILED\n" : "harness 2 ok\n");
    return fails != 0;
}
"""
mips_src = 'static int g_mip0_full = -1;\n' + body('static UINT mad_full_mips(const D3D12_RESOURCE_DESC *d)') + '\n' + mips
check('the kernel\'s predicate lines are where the harness looks', len(lo_line) == 1 and len(hi_line) == 1)
if cc and len(lo_line) == 1 and len(hi_line) == 1:
    with tempfile.TemporaryDirectory(prefix='madeira-ffx2-') as tmp:
        src = Path(tmp) / 'ffx2.c'
        exe = Path(tmp) / 'ffx2'
        src.write_text(harness2.replace('@MIPS@', mips_src).replace('@LO@', lo_line[0]).replace('@HI@', hi_line[0]))
        b = subprocess.run([cc, '-std=gnu11', '-Wall', '-Wno-unused-function', str(src), '-o', str(exe)],
                           capture_output=True, text=True)
        check('harness 2 compiles', b.returncode == 0)
        if b.returncode != 0:
            print(b.stderr[-2000:])
        else:
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            print(run.stdout.rstrip())
            check('the kernel\'s NaN/Inf rule and the full-chain count behave', run.returncode == 0)

print('PASS' if ok else 'FAILED')
raise SystemExit(0 if ok else 1)
