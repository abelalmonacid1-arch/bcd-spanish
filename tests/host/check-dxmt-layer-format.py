#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""DXMT's presenter: CAMetalLayer never gets a format it refuses.

Warcraft III (32-bit D3D9, build 559, log war3.exe 2026-10-16 22:24:07) made
an 800x600 R5G6B5 device; the first Present set B5G6R5Unorm on the layer and
the app ended: "'CAMetalLayerInvalid', reason: 'invalid pixel format 40'".

Checks:
  - madeira_layer_format, cut out of the committed dxmt/src/dxmt/dxmt_presenter.cpp
    and run on the host against winemetal.h's enum:
    - the layer formats (BGRA8, RGBA16F, RGB10A2, BGR10A2, the XR formats,
      their sRGB forms) pass unchanged, swizzle bits included
      (D3D9 X8R8G8B8 is BGRX8Unorm), so a chain that worked is unchanged;
    - Invalid (LEGO City Undercover BHZRNE, build 600), B5G6R5 (R5G6B5),
      BGR5A1 (X1R5G5B5 / A1R5G5B5), A1BGR5, ABGR4 and RGBA8 become BGRA8Unorm;
    - at most 4 log lines;
  - the present pipeline takes its format from layer_props_.pixel_format,
    the field the layer gets;
  - the source of the 64-bit d3d11-src.dll (build/src/dxmt-d3d11-src) has the
    same presenter fix (LEGO City Undercover X025QA, round 660);
  - CI runs this check.
The host run is skipped when no C++ compiler is found.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok = ok and bool(cond)


src = pathlib.Path(os.environ.get("DXMT_SRC_DIR", R / "dxmt")) / "src"
header = src / "winemetal/winemetal.h"
names = ("Invalid", "A1BGR5Unorm", "ABGR4Unorm", "B5G6R5Unorm", "BGR5A1Unorm", "RGBA8Unorm", "BGRA8Unorm",
         "BGRA8Unorm_sRGB", "RGB10A2Unorm", "BGR10A2Unorm", "RGBA16Float", "BGRA10_XR", "BGRA10_XR_sRGB",
         "BGR10_XR", "BGR10_XR_sRGB")
fallback = {"Invalid": 0, "B5G6R5Unorm": 40, "A1BGR5Unorm": 41, "ABGR4Unorm": 42, "BGR5A1Unorm": 43,
            "RGBA8Unorm": 70, "BGRA8Unorm": 80, "BGRA8Unorm_sRGB": 81, "RGB10A2Unorm": 90, "BGR10A2Unorm": 94,
            "RGBA16Float": 115, "BGRA10_XR": 552, "BGRA10_XR_sRGB": 553, "BGR10_XR": 554, "BGR10_XR_sRGB": 555}
vals = dict(fallback)
presenter = src / "dxmt/dxmt_presenter.cpp"
pres = presenter.read_text()
fn = pres[pres.index("static WMTPixelFormat\nmadeira_layer_format"):pres.index("\nbool\nPresenter::changeLayerProperties")]
if header.is_file():
    h = header.read_text()
    for n in names:
        m = re.search(r"\bWMTPixelFormat%s = (\d+)," % re.escape(n), h)
        check(f"winemetal.h: WMTPixelFormat{n} = {fallback[n]}", m and int(m.group(1)) == fallback[n])
    check("winemetal.h: AlphaIsOne is 0x00800000 and in the custom swizzle mask",
          "WMTPixelFormatAlphaIsOne = 0x00800000," in h and "WMTPixelFormatCustomSwizzle = WMTPixelFormatRGB1Swizzle |" in h)

cxx = shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")
if not cxx:
    print("SKIP host run: no C++ compiler")
else:
    enum = ",\n".join(f"  WMTPixelFormat{n} = {vals[n]}" for n in names)
    harness = r'''
#include <atomic>
#include <cstdint>
#include <cstdio>
enum WMTPixelFormat : uint32_t {
''' + enum + r''',
  WMTPixelFormatAlphaIsOne = 0x00800000,
  WMTPixelFormatBGRX8Unorm = WMTPixelFormatAlphaIsOne | WMTPixelFormatBGRA8Unorm,
  WMTPixelFormatR001Swizzle = 0x00400000,
  WMTPixelFormat0R01Swizzle = 0x00200000,
  WMTPixelFormatGBARSwizzle = 0x00100000,
  WMTPixelFormatCustomSwizzle = WMTPixelFormatAlphaIsOne | WMTPixelFormatR001Swizzle | WMTPixelFormat0R01Swizzle | WMTPixelFormatGBARSwizzle,
};
#define ORIGINAL_FORMAT(format) (format & ~WMTPixelFormatCustomSwizzle)
static int lines;
#define WARN(...) (lines++)
''' + fn + r'''
int main() {
  const WMTPixelFormat keep[] = {WMTPixelFormatBGRA8Unorm, WMTPixelFormatBGRX8Unorm,
    WMTPixelFormatBGRA8Unorm_sRGB, WMTPixelFormatRGBA16Float, WMTPixelFormatRGB10A2Unorm, WMTPixelFormatBGR10A2Unorm,
    WMTPixelFormatBGRA10_XR, WMTPixelFormatBGRA10_XR_sRGB, WMTPixelFormatBGR10_XR, WMTPixelFormatBGR10_XR_sRGB};
  const WMTPixelFormat fix[] = {WMTPixelFormatInvalid, (WMTPixelFormat)(WMTPixelFormatAlphaIsOne | WMTPixelFormatInvalid),
    WMTPixelFormatB5G6R5Unorm, WMTPixelFormatBGR5A1Unorm, WMTPixelFormatA1BGR5Unorm,
    WMTPixelFormatABGR4Unorm, (WMTPixelFormat)(WMTPixelFormatGBARSwizzle | WMTPixelFormatABGR4Unorm),
    WMTPixelFormatRGBA8Unorm};
  for (auto f : keep)
    if (madeira_layer_format(f) != f) { printf("FAIL format %u changed\n", (unsigned)f); return 1; }
  if (lines) { printf("FAIL a layer format logged\n"); return 1; }
  for (int i = 0; i < 3; i++)
    for (auto f : fix)
      if (madeira_layer_format(f) != WMTPixelFormatBGRA8Unorm) { printf("FAIL format %u kept\n", (unsigned)f); return 1; }
  if (lines != 4) { printf("FAIL %d log lines, not 4\n", lines); return 1; }
  printf("harness ok\n");
  return 0;
}
'''
    with tempfile.TemporaryDirectory() as tmp:
        c = os.path.join(tmp, "t.cpp")
        exe = os.path.join(tmp, "t")
        open(c, "w").write(harness)
        b = subprocess.run([cxx, "-std=c++17", "-Wall", "-Werror", "-o", exe, c], capture_output=True, text=True)
        check("madeira_layer_format builds on the host", b.returncode == 0)
        if b.returncode:
            print(b.stderr[-2000:])
        else:
            r = subprocess.run([exe], capture_output=True, text=True)
            print(r.stdout.strip())
            check("layer formats pass unchanged; Invalid, 16-bit, 4444 and RGBA8 become BGRA8Unorm; 4 log lines at most",
                  r.returncode == 0)

check("the layer and the present pipeline take the same field",
      "layer_props_.pixel_format = madeira_layer_format(Forget_sRGB(format));" in pres
      and "present_pipeline.colors[0].pixel_format = layer_props_.pixel_format;" in pres)

wf = (R / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-dxmt-layer-format.py" in wf)

# Round 660 (M002): a 64-bit Direct3D 11 game gets the fix only through d3d11-src.dll (LEGO City Undercover X025QA ended with format 0 on
# build 653, the 32-bit DLLs having had the fix since build 559).
d11 = (R / "build/src/dxmt-d3d11-src/src/dxmt/dxmt_presenter.cpp").read_text()
check("d3d11-src.dll's source has the same presenter fix",
      fn in d11 and "layer_props_.pixel_format = madeira_layer_format(Forget_sRGB(format));" in d11)

print("PASS: dxmt layer format" if ok else "FAILED: dxmt layer format")
sys.exit(0 if ok else 1)
