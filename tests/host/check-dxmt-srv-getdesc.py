#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""An SRV's GetDesc reports the real mip count (madeira-bcd, round 624): Dark Souls III, opt-in.

Dark Souls III (Steam 374320; 10 logs of builds 565-622) wrote through NULL 26 s in: it made SRVs with MipLevels = -1 ("all
mips"), read the description back with GetDesc and sized an array with the count; DXMT returned 0xFFFFFFFF. With
env.MADEIRA_SRV_GETDESC_RESOLVE = 1 (or d3d11.srvGetDescResolve=1) DXMT resolves MipLevels and ArraySize = -1 in the
description the view keeps; the Metal view is made from the translated copy as before. Default off.
"""
import os, pathlib, shutil, subprocess, sys, tempfile

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name)
    if not cond:
        ok = False
        if detail:
            print('     ' + str(detail)[:1500])


F = 'd3d11/d3d11_texture_device.cpp'
trees = [(name, d) for name, d in (('dxmt', pathlib.Path(os.environ.get('DXMT_SRC_DIR', R / 'dxmt')) / 'src'),
                                   ('dxmt-d3d11-src', R / 'build/src/dxmt-d3d11-src/src')) if (d / F).exists()]
if not trees:
    check('dxmt sources are there (set DXMT_SRC_DIR, or tools/src.sh dxmt-d3d11-src)', False)
for name, src in trees:
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        text = (src / F).read_text()
        # The resolver itself, compiled on the host with stand-in types (the names and members of d3d11.h's SRV description).
        helper = text[text.index('template <typename SrvDesc>'):]
        helper = helper[:helper.index('} // namespace')]
        harness = r'''
#include <atomic>
#include <cstdint>
#include <cstdio>
typedef unsigned int UINT;
enum { D3D11_SRV_DIMENSION_UNKNOWN, D3D11_SRV_DIMENSION_BUFFER, D3D11_SRV_DIMENSION_TEXTURE1D, D3D11_SRV_DIMENSION_TEXTURE1DARRAY,
       D3D11_SRV_DIMENSION_TEXTURE2D, D3D11_SRV_DIMENSION_TEXTURE2DARRAY, D3D11_SRV_DIMENSION_TEXTURE2DMS, D3D11_SRV_DIMENSION_TEXTURE2DMSARRAY,
       D3D11_SRV_DIMENSION_TEXTURE3D, D3D11_SRV_DIMENSION_TEXTURECUBE, D3D11_SRV_DIMENSION_TEXTURECUBEARRAY };
struct Desc {
  int ViewDimension;
  struct { UINT MostDetailedMip, MipLevels; } Texture1D, Texture2D, Texture3D, TextureCube;
  struct { UINT MostDetailedMip, MipLevels, FirstArraySlice, ArraySize; } Texture1DArray, Texture2DArray;
  struct { UINT FirstArraySlice, ArraySize; } Texture2DMSArray;
  struct { UINT MostDetailedMip, MipLevels, First2DArrayFace, NumCubes; } TextureCubeArray;
};
static int logged;
#define ERR(...) (logged++)
''' + helper + r'''
int main() {
  int fails = 0;
  Desc d = {}; d.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2D; d.Texture2D.MostDetailedMip = 2; d.Texture2D.MipLevels = ~0u;
  MadeiraResolveSrvCounts(d, 10, 1); if (d.Texture2D.MipLevels != 8) { puts("FAIL 2D: -1 from mip 2 of 10 is 8"); fails++; }
  d = Desc{}; d.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2D; d.Texture2D.MipLevels = 5;
  MadeiraResolveSrvCounts(d, 10, 1); if (d.Texture2D.MipLevels != 5) { puts("FAIL 2D: an explicit count is kept"); fails++; }
  d = Desc{}; d.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2D; d.Texture2D.MostDetailedMip = 12; d.Texture2D.MipLevels = ~0u;
  MadeiraResolveSrvCounts(d, 10, 1); if (d.Texture2D.MipLevels != 1) { puts("FAIL 2D: past the end gives 1, never 0 or a wrap"); fails++; }
  d = Desc{}; d.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2DARRAY; d.Texture2DArray.MipLevels = ~0u; d.Texture2DArray.FirstArraySlice = 1;
  d.Texture2DArray.ArraySize = ~0u;
  MadeiraResolveSrvCounts(d, 4, 6); if (d.Texture2DArray.MipLevels != 4 || d.Texture2DArray.ArraySize != 5) { puts("FAIL 2D array"); fails++; }
  d = Desc{}; d.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2DMSARRAY; d.Texture2DMSArray.ArraySize = ~0u;
  MadeiraResolveSrvCounts(d, 1, 3); if (d.Texture2DMSArray.ArraySize != 3) { puts("FAIL MS array"); fails++; }
  d = Desc{}; d.ViewDimension = D3D11_SRV_DIMENSION_TEXTURECUBEARRAY; d.TextureCubeArray.MipLevels = ~0u; d.TextureCubeArray.NumCubes = 2;
  MadeiraResolveSrvCounts(d, 7, 12); if (d.TextureCubeArray.MipLevels != 7 || d.TextureCubeArray.NumCubes != 2) { puts("FAIL cube array"); fails++; }
  d = Desc{}; d.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE3D; d.Texture3D.MipLevels = ~0u; d.Texture1D.MipLevels = ~0u;
  MadeiraResolveSrvCounts(d, 3, 1); if (d.Texture3D.MipLevels != 3) { puts("FAIL 3D"); fails++; }
  d = Desc{}; d.ViewDimension = D3D11_SRV_DIMENSION_BUFFER; d.Texture2D.MipLevels = ~0u;
  MadeiraResolveSrvCounts(d, 3, 1); if (d.Texture2D.MipLevels != ~0u) { puts("FAIL a buffer view is not touched"); fails++; }
  if (logged < 1) { puts("FAIL nothing was logged"); fails++; }
  if (!fails) puts("resolver-ok");
  return fails != 0;
}
'''
        cxx = shutil.which('c++') or shutil.which('clang++')
        if cxx:
            c = t / 'h.cpp'; c.write_text(harness)
            b = subprocess.run([cxx, '-std=c++17', '-Wall', '-Werror', '-o', str(t / 'h'), str(c)], capture_output=True, text=True)
            check(f'{name}: the resolver compiles on the host with stand-in types', b.returncode == 0, b.stderr)
            if b.returncode == 0:
                r = subprocess.run([str(t / 'h')], capture_output=True, text=True)
                check(f'{name}: it resolves -1 counts to what the resource has from the first mip / slice on, keeps explicit ones and never gives 0',
                      r.returncode == 0 and 'resolver-ok' in r.stdout, r.stdout + r.stderr)
        else:
            print('skip the host compile: no C++ compiler')

print('PASS: DXMT SRV GetDesc mip count' if ok else 'FAILED: DXMT SRV GetDesc mip count')
sys.exit(0 if ok else 1)
