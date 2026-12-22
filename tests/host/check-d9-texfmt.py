#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[d3d9-tex-fmt]: which texture formats a Direct3D 9 game creates (round 624, Discord forum item 11).

LEGO Batman, Silent Hunter 3 ("pink popping textures") and Requiem: Avenging Angel (solid black UI sprites) draw wrong textures on
DXMT's 32-bit Direct3D 9, and no log line says which formats they create. The dxmt submodule's CreateTexture, CreateCubeTexture and
CreateVolumeTexture report each distinct (kind, format, pool, usage), first sight and the 100th and 1000th creation, 40 lines at
most, as part of the D3D9 census (off with MADEIRA_D3D9_CENSUS=0).

Checks, on dxmt/src/d3d9 (or $DXMT_SRC_DIR/src/d3d9): CI runs this check; each create reports right after its format lowering, with
its kind and sizes; textureFormat itself cut from the census and compiled on the host (C++20), driven: the line's fields, a FOURCC
by its letters, a format DXMT cannot create, the 100th and 1000th creations, the 40-line budget, the 64-key table, nothing while the
census is off. SKIP of the source part (exit 0) when no dxmt sources are available.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
src = pathlib.Path(os.environ.get("DXMT_SRC_DIR", R / "dxmt")) / "src"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1800]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (R / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-d9-texfmt.py" in wf)

if not (src / "d3d9" / "d3d9_census.cpp").is_file():
    print(f"SKIP: no dxmt sources at {src} (check out the submodule or set DXMT_SRC_DIR)")
    print("PASS: d3d9 texture formats (static part)" if ok else "FAIL: d3d9 texture formats")
    sys.exit(0 if ok else 1)

with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    d9 = src / "d3d9"
    after = {f: (d9 / f).read_text() for f in ("d3d9_census.hpp", "d3d9_census.cpp", "d3d9_device.cpp")}

    dev = after["d3d9_device.cpp"]
    def fbody(sig):
        a = dev.index(sig)
        return dev[a:dev.index("\n}\n", a)]
    tex, vol, cube = fbody("MTLD3D9Device::CreateTexture(\n"), fbody("MTLD3D9Device::CreateVolumeTexture(\n"), fbody("MTLD3D9Device::CreateCubeTexture(\n")
    check("CreateTexture reports right after its format lowering (the NULL render target folded in), before the reject",
          tex.count("census::textureFormat(0, (unsigned)Format, (unsigned)Pool, (unsigned)Usage, (unsigned)pixelFormat, Width, Height, 1,") == 1
          and tex.index("pixelFormat = WMTPixelFormatBGRA8Unorm;") < tex.index("census::textureFormat(0,")
          < tex.index("if (pixelFormat == WMTPixelFormatInvalid && !IsScratchableUnsupportedFormat(Format)) {"))
    check("CreateVolumeTexture and CreateCubeTexture report right after theirs, with depth and the six faces",
          vol.count("census::textureFormat(2, (unsigned)Format, (unsigned)Pool, (unsigned)Usage, (unsigned)pixelFormat, Width, Height, Depth,") == 1
          and vol.index("D3DFormatToMetal(Format, D3D9FormatUsage::SampleableTexture);") < vol.index("census::textureFormat(2,")
          and cube.count("census::textureFormat(1, (unsigned)Format, (unsigned)Pool, (unsigned)Usage, (unsigned)pixelFormat, EdgeLength, EdgeLength, 6,") == 1
          and cube.index("D3DFormatToMetal(Format, formatUsage);") < cube.index("census::textureFormat(1,"))

    cpp = after["d3d9_census.cpp"]
    fn = cpp[cpp.index("void textureFormat(unsigned kind, unsigned format, unsigned pool"):]
    fn = fn[:fn.index("\n}\n") + 3]
    harness = r'''
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <string>
static bool g_on = true;
static std::string out;
static unsigned lines_out;
namespace Logger { static void info(const std::string &s) { out += s + "\n"; lines_out++; } }
@FN@
int main(int argc, char **argv) {
  if (argc > 1) g_on = false;
  textureFormat(0, 26, 1, 0, 42, 256, 256, 1, 1);                       /* A4R4G4B4, managed */
  textureFormat(0, 0x31545844u, 0, 0, 130, 512, 512, 1, 10);            /* DXT1 */
  textureFormat(1, 41, 0, 0, 0, 64, 64, 6, 1);                          /* P8: none */
  for (int i = 1; i < 1000; i++) textureFormat(0, 26, 1, 0, 42, 32, 32, 1, 1);   /* 100th and 1000th */
  textureFormat(2, 21, 0, 0x200, 80, 16, 16, 16, 0);                    /* volume, A8R8G8B8, usage */
  for (unsigned f = 100; f < 200; f++) textureFormat(0, f, 0, 0, 1, 8, 8, 1, 1);   /* a hundred more keys */
  printf("%s", out.c_str());
  printf("lines=%u\n", lines_out);
  return 0;
}
'''
    cxx = shutil.which("c++") or shutil.which("clang++")
    (t / "h.cpp").write_text(harness.replace("@FN@", fn))
    b = subprocess.run([cxx, "-std=c++20", "-Wall", "-Wextra", "-o", str(t / "h"), str(t / "h.cpp")], capture_output=True, text=True)
    check("textureFormat compiles on the host as C++20 (-Wall -Wextra)", b.returncode == 0, b.stderr[-1500:])
    if b.returncode == 0:
        out = subprocess.run([str(t / "h")], capture_output=True, text=True).stdout
        lines = out.splitlines()
        check("first sight: kind, format, pool, usage, the Metal format, size and levels",
              lines[0] == "[d3d9-tex-fmt] 2D fmt=26 pool=MANAGED usage=0 metal=42 first=256x256x1 levels=1 count=1", lines[:3])
        check("a FOURCC by its letters; a format DXMT cannot create says so",
              lines[1] == "[d3d9-tex-fmt] 2D fmt=DXT1 pool=DEFAULT usage=0 metal=130 first=512x512x1 levels=10 count=1"
              and lines[2] == "[d3d9-tex-fmt] cube fmt=41 pool=DEFAULT usage=0 metal=0 (none: the create fails) first=64x64x6 levels=1 count=1", lines[:3])
        check("the 100th and 1000th creation of a key are reported again, nothing in between",
              lines[3].endswith("first=32x32x1 levels=1 count=100") and lines[4].endswith("first=32x32x1 levels=1 count=1000")
              and lines[5] == "[d3d9-tex-fmt] volume fmt=21 pool=DEFAULT usage=0x200 metal=80 first=16x16x16 levels=0 count=1", lines[3:6])
        check("40 lines at most a process (the table holds 64 keys)", lines[-1] == "lines=40" and len(lines) == 41, lines[-3:])
        off = subprocess.run([str(t / "h"), "off"], capture_output=True, text=True).stdout
        check("the census off: nothing", off.strip() == "lines=0", off)

print("PASS: d3d9 texture formats" if ok else "FAIL: d3d9 texture formats")
sys.exit(0 if ok else 1)
