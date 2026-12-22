#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply. See LICENSE-BCD.md.
"""Compile the internal 2D texture and ResizeBuffers guards of the dxmt submodule with valid and invalid descriptor inputs,
and check that only allocated textures are counted in the memory census."""

import os
from pathlib import Path
import subprocess
import tempfile

MARKER = 'Modified by BCD (2026-12-02, internal DXMT texture bounds)'
RESOURCE = 'd3d11/d3d11_resource_helper.cpp'
SWAPCHAIN = 'd3d11/d3d11_swapchain.cpp'
TEXTURE = 'dxmt/dxmt_texture.cpp'

repo = Path(__file__).resolve().parents[2]
candidates = (Path(os.environ.get('DXMT_SRC', repo / 'dxmt')) / 'src', Path.home() / 'madeira-bcd/dxmt/src')
dxmt = next((p for p in candidates if (p / RESOURCE).is_file()), None)
if dxmt is None:
    print('skip: no DXMT sources')
    raise SystemExit(0)


def guard(name, start, end):
    """The marked guard in a committed source file: from start (which must lead to the marker) to the first end after the marker."""
    source = (dxmt / name).read_text()
    assert source.count(MARKER) == 1, name
    assert '#include <atomic>' in source, name
    marker = source.index(MARKER)
    begin = source.rindex(start, 0, marker)
    assert marker - begin < len(start) + 16, name
    return source[begin:source.index(end, marker) + len(end)]


with tempfile.TemporaryDirectory(prefix='dxmt-internal-textures-') as tmp:
    root = Path(tmp)
    code = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <climits>
#define WARN(...)
using UINT = unsigned;
constexpr int E_INVALIDARG = -2, DXGI_ERROR_INVALID_CALL = -3, D3D11_RESOURCE_DIMENSION_TEXTURE2D = 2;
constexpr UINT D3D11_REQ_TEXTURE2D_U_OR_V_DIMENSION = 16384, D3D11_REQ_TEXTURE2D_ARRAY_AXIS_DIMENSION = 2048;
static int texture2d(int Dimension, UINT Width, UINT Height, UINT ArraySize) {
  UINT Depth = 1, SampleCount = 1;
@RESOURCE@
  return 0;
}
struct Size { UINT Width, Height; };
static Size window {800, 600};
namespace wsi {
void getWindowSize(int, UINT *w, UINT *h) { *w = window.Width; *h = window.Height; }
}
static int resize(UINT Width, UINT Height, Size &desc_) {
  int hWnd = 0;
@SWAPCHAIN@
  return 0;
}
int main() {
  assert(texture2d(2, UINT_MAX, UINT_MAX, 1) == E_INVALIDARG);
  assert(texture2d(2, 16384, 16385, 1) == E_INVALIDARG);
  assert(texture2d(2, 16384, 16384, 2049) == E_INVALIDARG);
  assert(texture2d(2, 16384, 16384, 2048) == 0);
  assert(texture2d(2, 0, 16, 1) == E_INVALIDARG);
  assert(texture2d(1, 2049, 16, 1) == 0);
  Size desc {640, 480};
  assert(resize(UINT_MAX, UINT_MAX, desc) == DXGI_ERROR_INVALID_CALL);
  assert(desc.Width == 640 && desc.Height == 480);
  assert(resize(0, 600, desc) == 0 && desc.Width == 800 && desc.Height == 600);
  window = {UINT_MAX, 900};
  assert(resize(0, 0, desc) == DXGI_ERROR_INVALID_CALL && desc.Width == 800 && desc.Height == 600);
  window = {0, 0};
  assert(resize(0, 0, desc) == 0 && desc.Width == 0 && desc.Height == 0);
}
'''
    code = code.replace('@RESOURCE@', guard(RESOURCE, '  if (Width == 0 || Height == 0 || Depth == 0 || ArraySize == 0 || SampleCount == 0)\n    return E_INVALIDARG;\n', '\n  }\n'))
    code = code.replace('@SWAPCHAIN@', guard(SWAPCHAIN, '    // ', '    desc_.Height = Height;\n'))
    source = (dxmt / TEXTURE).read_text()
    assert 'const uint64_t allocated_bytes = texture ? mem_census_texture_bytes(info) : 0;' in source
    assert 'ta->census_bytes_ = allocated_bytes;\n  mem_census_add(MEMOWN_TEX_PRIVATE, ta->census_bytes_);' in source
    c = root / 'size.cpp'
    exe = root / 'size'
    c.write_text(code)
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-Werror', str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print('PASS: oversized internal 2D textures and swap-chain dimensions are rejected before allocation')
