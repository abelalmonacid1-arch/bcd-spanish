#!/usr/bin/env python3
"""clear-rects: ClearRenderTargetView / ClearDepthStencilView rectangles honoured.

madeira-d3d12 cleared the whole view whatever rectangles the game passed (a
Metal load action has no rectangle). Horizon Zero Dawn (build 480, 2026-10-09
20:37) began to pass them with its first gameplay frames and its image was
badly corrupted. With the opt-in switch a clear whose rectangles do not cover
the view becomes a pass of its own: the target loaded and stored, one
full-target triangle per rectangle under a scissor, drawn with clear functions
from the helper library (mad_kernels.metal), as DXMT's D3D11 ClearView does.
"""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
pe = (root / 'madeira-d3d12/src/pe/madeira_d3d12.c').read_text()
ok = True


def check(what, cond):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what)
    ok &= bool(cond)


def body(sig):
    start = pe.index(sig)
    while pe.index(';', start) < pe.index('{', start):
        start = pe.index(sig, start + 1)
    brace = pe.index('{', start)
    depth = 0
    for i in range(brace, len(pe)):
        if pe[i] == '{':
            depth += 1
        elif pe[i] == '}':
            depth -= 1
            if depth == 0:
                return pe[start:i + 1]
    raise AssertionError('unterminated: ' + sig)


rec = body('static int mad_clear_rects_record(struct mad_list *l, const struct mad_resource *r, const struct mad_rtvp *v,')

kind = body('static int mad_pf_int_kind(enum WMTPixelFormat pf)')
harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
typedef uint32_t UINT32; typedef unsigned UINT; typedef long LONG; typedef uint16_t UINT16;
typedef struct { LONG left, top, right, bottom; } D3D12_RECT;
static LONG InterlockedIncrement(volatile LONG *p) { return ++*p; }
static int logs;
static void d3d12_log(const char *fmt, ...) { (void)fmt; logs++; }
static int sw = 1, g_clear_rects = -1;
static volatile LONG g_crect_empty;
static int mad_clear_rects_on(void) { return sw; }
static int mad_grow(void **p, unsigned *cap, unsigned need, size_t sz) {
    if (need <= *cap) return 1;
    *p = realloc(*p, need * sz); *cap = need; return *p != NULL;
}
struct mad_rtvp { UINT16 level, slice, layers, plane; };
struct mad_resource { UINT32 width, height; unsigned serial; };
struct mad_list { UINT32 *cdata; unsigned ncdata, cdcap; };
enum WMTPixelFormat { WMTPixelFormatR8Unorm = 10, WMTPixelFormatR8Uint = 13, WMTPixelFormatR8Sint = 14, WMTPixelFormatR16Uint = 23,
  WMTPixelFormatR16Sint = 24, WMTPixelFormatRG8Uint = 33, WMTPixelFormatRG8Sint = 34, WMTPixelFormatR32Uint = 53,
  WMTPixelFormatR32Sint = 54, WMTPixelFormatRG16Uint = 63, WMTPixelFormatRG16Sint = 64, WMTPixelFormatRGBA8Uint = 73,
  WMTPixelFormatRGBA8Sint = 74, WMTPixelFormatRGB10A2Uint = 91, WMTPixelFormatRG32Uint = 103, WMTPixelFormatRG32Sint = 104,
  WMTPixelFormatRGBA16Uint = 113, WMTPixelFormatRGBA16Sint = 114, WMTPixelFormatRGBA32Uint = 123, WMTPixelFormatRGBA32Sint = 124,
  WMTPixelFormatRGBA16Float = 115, WMTPixelFormatBGRA8Unorm = 80 };
''' + kind + '\n' + rec + r'''
static int bad;
#define EXPECT(c, what) do { if (!(c)) { printf("FAIL %s\n", what); bad = 1; } else printf("ok   %s\n", what); } while (0)
int main(void) {
    struct mad_list l = { 0 };
    struct mad_resource r = { 1408, 648, 7 };
    struct mad_rtvp v0 = { 0, 0, 1, 0 }, v1 = { 1, 0, 1, 0 };
    D3D12_RECT whole = { 0, 0, 1408, 648 }, big = { -5, -5, 5000, 5000 }, part = { 100, 50, 600, 300 };
    D3D12_RECT edge = { 1300, 600, 1600, 900 }, out = { 2000, 2000, 2100, 2100 }, empty = { 10, 10, 10, 20 };
    D3D12_RECT two[2] = { { 0, 0, 704, 648 }, { 704, 0, 1408, 324 } }, mixed[3] = { { 5, 5, 6, 6 }, { 3000, 0, 3001, 1 }, { 0, 0, 0, 0 } };
    UINT at = 99;
    int n;

    EXPECT(mad_clear_rects_record(&l, &r, &v0, 0, NULL, 0, &at) == 0 && l.ncdata == 0, "no rectangles: the whole view");
    EXPECT(mad_clear_rects_record(&l, &r, &v0, 1, &whole, 0, &at) == 0 && l.ncdata == 0, "a rectangle equal to the view: the whole view");
    EXPECT(mad_clear_rects_record(&l, &r, &v0, 1, &big, 1, &at) == 0, "a rectangle larger than the view: the whole view");
    EXPECT(mad_clear_rects_record(&l, &r, &v0, 2, (D3D12_RECT[]){ part, big }, 0, &at) == 0, "any covering rectangle: the whole view");
    n = mad_clear_rects_record(&l, &r, &v0, 1, &part, 1, &at);
    EXPECT(n == 1 && at == 0 && l.ncdata == 4 && l.cdata[0] == 100 && l.cdata[1] == 50 && l.cdata[2] == 600 && l.cdata[3] == 300,
           "a partial rectangle is stored as x0, y0, x1, y1");
    n = mad_clear_rects_record(&l, &r, &v0, 1, &edge, 0, &at);
    EXPECT(n == 1 && at == 4 && l.cdata[4] == 1300 && l.cdata[5] == 600 && l.cdata[6] == 1408 && l.cdata[7] == 648,
           "a rectangle over the edge is clipped to the view");
    n = mad_clear_rects_record(&l, &r, &v1, 1, &part, 0, &at);
    EXPECT(n == 1 && l.cdata[at + 2] == 600 && l.cdata[at + 3] == 300, "inside a level-1 view (704x324) it stays");
    n = mad_clear_rects_record(&l, &r, &v1, 1, &edge, 0, &at);
    EXPECT(n == -1, "outside a level-1 view: nothing to clear");
    n = mad_clear_rects_record(&l, &r, &v0, 2, two, 0, &at);
    EXPECT(n == 2 && l.cdata[at + 4] == 704 && l.cdata[at + 7] == 324, "two halves: both stored (D3D12 clears their union)");
    {
        unsigned before = l.ncdata;
        EXPECT(mad_clear_rects_record(&l, &r, &v0, 1, &out, 0, &at) == -1 && l.ncdata == before, "all outside: nothing stored, nothing cleared");
        EXPECT(mad_clear_rects_record(&l, &r, &v0, 1, &empty, 0, &at) == -1, "an empty rectangle clears nothing");
        n = mad_clear_rects_record(&l, &r, &v0, 3, mixed, 0, &at);
        EXPECT(n == 1 && l.ncdata == before + 4 && l.cdata[at] == 5, "only the rectangles with area are kept");
    }
    EXPECT(g_crect_empty == 3, "clears with nothing inside are counted");
    sw = 0;
    EXPECT(mad_clear_rects_record(&l, &r, &v0, 1, &part, 0, &at) == 0, "switch off: the whole view, as before");
    EXPECT(mad_pf_int_kind(WMTPixelFormatRGBA8Uint) == 1 && mad_pf_int_kind(WMTPixelFormatRGB10A2Uint) == 1 &&
           mad_pf_int_kind(WMTPixelFormatR32Sint) == 2 && mad_pf_int_kind(WMTPixelFormatRGBA16Float) == 0 &&
           mad_pf_int_kind(WMTPixelFormatBGRA8Unorm) == 0, "integer targets take the uint / sint fragment");
    printf("%s\n", bad ? "harness FAILED" : "harness ok");
    return bad;
}
'''

cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
if not cc:
    check('a host C compiler', False)
else:
    with tempfile.TemporaryDirectory(prefix='madeira-crect-') as tmp:
        src = Path(tmp) / 'crect.c'
        exe = Path(tmp) / 'crect'
        src.write_text(harness)
        b = subprocess.run([cc, '-std=gnu11', '-Wall', '-Wno-unused-function', str(src), '-o', str(exe)], capture_output=True, text=True)
        check('the record helper compiles on the host', b.returncode == 0)
        if b.returncode:
            print(b.stderr[-3000:])
        else:
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            print(run.stdout, end='')
            check('the record helper behaves', run.returncode == 0)

if not ok:
    sys.exit(1)
print('PASS: clear-rects')
