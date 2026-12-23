#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Value 2 of MADEIRA_MIP_CLAMP_AUTO: single-level BC textures at half size and the auto clamp from 256 px (round 677, agent G3 S1;
the owner's decision of 2026-11-19; the dxmt-d3d11-src variant, d3d11-src.dll only). No Wine, no GPU.

Shroom and Gloom (7 logs, build 665: killed at 4,043-4,087 of 4,095 MB, 958 of 960 BC textures single-level), Schedule I (EM08Q8)
and Nunholy (DBG514) die of BC textures a GPU without BC sampling expands to RGBA8; neither existing clamp can shrink them.
"""
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
SRC = R / "dxmt/src"
VSRC = R / "build/src/dxmt-d3d11-src/src"
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-1500:]) if detail and not cond else ""))
    if not cond:
        failures += 1


cxx = shutil.which("clang++") or shutil.which("c++")


def compile_run(t, name, code, extra=()):
    (t / f"{name}.cpp").write_text(code)
    b = subprocess.run([cxx, "-std=c++20", "-O1", "-I", str(t), *map(str, extra), str(t / f"{name}.cpp"), "-o", str(t / name)],
                       capture_output=True, text=True)
    if b.returncode:
        return None, b.stderr
    p = subprocess.run([str(t / name)], capture_output=True, text=True)
    return p, ""


if not (VSRC / "d3d11/d3d11_texture_device.cpp").is_file():
    print(f"SKIP 2-3: no worktree at {VSRC.parent} (tools/src.sh dxmt-d3d11-src)")
else:
    with tempfile.TemporaryDirectory(prefix="bc-half-") as tmp:
        tmp = pathlib.Path(tmp)
        tree = VSRC
        init = (tree / "dxmt/dxmt_resource_initializer.cpp").read_text()

        # --- 2. the policy header on the host ---
        if not cxx:
            print("SKIP 2-3: no C++ compiler")
        else:
            shutil.copy(tree / "d3d11/d3d11_mip_clamp_policy.hpp", tmp / "policy.hpp")
            p, err = compile_run(tmp, "policy", r'''#include "policy.hpp"
#include <cstdio>
using namespace dxmt::mip_clamp;
int main() {
  const char *v[] = {"2", " 2 ", "1", "on", "22", "", "0", "2x", "\t2"};
  for (auto s : v) printf("%u", AutoLevel(s));
  printf(" %u", AutoLevel(nullptr));
  printf(" %d%d%d%d%d", AutoSizeEligibleAtLevel(512, 512, 1), AutoSizeEligibleAtLevel(512, 512, 2), AutoSizeEligibleAtLevel(1024, 64, 1),
         AutoSizeEligibleAtLevel(255, 255, 2), AutoSizeEligibleAtLevel(64, 256, 2));
  printf(" %d%d%d%d%d%d%d%d", SingleLevelHalfEligible(2560, 2412, 1, 1), SingleLevelHalfEligible(2561, 2412, 1, 1),
         SingleLevelHalfEligible(2560, 2410, 1, 1), SingleLevelHalfEligible(2560, 2412, 2, 1), SingleLevelHalfEligible(2560, 2412, 1, 2),
         SingleLevelHalfEligible(128, 128, 1, 1), SingleLevelHalfEligible(256, 256, 1, 1), SingleLevelHalfEligible(4096, 16, 1, 1));
  printf(" ");
  for (unsigned f = 60; f < 104; f++) if (HalfFormat(f)) printf("%u,", f);
  printf("\n");
}
''')
            check(p is not None, "the policy header builds on the host", err)
            if p:
                check(p.stdout.strip() == "221111112 1 01101 10000011 70,71,72,73,74,75,76,77,78,97,98,99,",
                      "AutoLevel, AutoSizeEligibleAtLevel, SingleLevelHalfEligible and HalfFormat answer as specified", p.stdout)
            # 6: the clamp of the committed d3d11.dll (no level) takes "2" as on, like "1".
            shutil.copy(SRC / "d3d11/d3d11_mip_clamp_policy.hpp", tmp / "pinned_policy.hpp")
            p, err = compile_run(tmp, "offvalue", '#include "pinned_policy.hpp"\n#include <cstdio>\nusing namespace dxmt::mip_clamp;\n'
                                 'int main() { const char *v[] = {"2", " 2 ", "1", "0", "off", "No"}; for (auto s : v) printf("%d", IsOffValue(s)); }\n')
            check(p is not None and p.stdout.strip() == "000111", "the pinned clamp's IsOffValue takes 2 as on (value 1 there)",
                  (p.stdout if p else err))

            # --- 3. the half decode against the full decode and a 2x2 box ---
            a = init.index("uint32_t bc_decode_texel_size(int kind) {")
            b = init.index("/* ml676: which REMAPPED formats")
            shutil.copy(tree / "dxmt/dxmt_bcn.hpp", tmp / "dxmt_bcn.hpp")
            random.seed(677)
            blocks = bytes(random.randrange(256) for _ in range(16 * 16 * 8))
            (tmp / "blocks.bin").write_bytes(blocks)
            p, err = compile_run(tmp, "decode", '#include "dxmt_bcn.hpp"\n#include <cstdio>\n#include <vector>\nnamespace dxmt {\n' + init[a:b] + r'''
}
using namespace dxmt;
int main() {
  FILE *f = fopen("BLOCKS", "rb"); std::vector<uint8_t> src(16 * 16 * 8); fread(src.data(), 1, src.size(), f); fclose(f);
  const uint32_t w = 64, h = 32;
  int kinds[] = {1, 2, 3, 7}; int bad = 0, n = 0;
  for (int kind : kinds) {
    const size_t blk = kind == 1 ? 8 : 16, pitch = (w / 4) * blk;
    std::vector<uint8_t> full(w * h * 4), half((w / 2) * (h / 2) * 4);
    bc_decode_image(src.data(), pitch, full.data(), w, h, kind);
    bc_decode_image_half(src.data(), pitch, half.data(), w, h, kind);
    for (uint32_t y = 0; y < h / 2; y++)
      for (uint32_t x = 0; x < w / 2; x++)
        for (int c = 0; c < 4; c++) {
          auto at = [&](uint32_t xx, uint32_t yy) { return (unsigned)full[(yy * w + xx) * 4 + c]; };
          unsigned want = (at(2 * x, 2 * y) + at(2 * x + 1, 2 * y) + at(2 * x, 2 * y + 1) + at(2 * x + 1, 2 * y + 1) + 2) / 4;
          n++; if (half[(y * (w / 2) + x) * 4 + c] != want) bad++;
        }
  }
  printf("%d %d\n", n, bad);
}
'''.replace("BLOCKS", str(tmp / "blocks.bin")), extra=[tree / "dxmt/dxmt_bcn.cpp"])
            check(p is not None, "bc_decode_image_half and bc_decode_image build on the host with dxmt_bcn", err)
            if p:
                check(p.stdout.strip() == "8192 0", "the half decode is exactly the 2x2 box of the full decode (BC1, BC2, BC3, BC7)", p.stdout)


# --- 6. value 2 keeps a GPU that samples BC on the committed d3d11.dll (2026-11-20) ---
for arch in ("arm64ec-windows", "i386-windows"):   # the 32-bit one is built in CI (a checkout without that step has none)
    f = R / "app/Madeira" / arch / "d3d11.dll"
    if arch == "i386-windows" and not f.is_file():
        print("SKIP the 32-bit d3d11.dll: not built in this checkout")
        continue
    dll = f.read_bytes() if f.is_file() else b""
    check(b"MADEIRA_MIP_CLAMP_AUTO" in dll and b"ml2000 auto on" in dll and b"[bc-half]" not in dll,
          f"the committed {arch} d3d11.dll has the ml2000 clamp and no level 2")
bridge = (R / "app/Madeira/WineProcessBridge.m").read_text()
fa = bridge.find("static bool bcd_mip_clamp_auto_level2(const char *v)")
fb = bridge.find("\n}\n", fa)
check(fa > 0 and fb > fa, "WineProcessBridge.m has bcd_mip_clamp_auto_level2")
if cxx and fa > 0 and fb > fa:
    with tempfile.TemporaryDirectory(prefix="bc-half-app-") as tmp:
        tmp = pathlib.Path(tmp)
        p, err = compile_run(tmp, "level2", "#include <cstdio>\n" + bridge[fa:fb + 2] + r'''
int main() {
  const char *v[] = {"2", " 2 ", "1", "on", "22", "", "0", "2x", "\t2"};
  for (auto s : v) printf("%d", bcd_mip_clamp_auto_level2(s));
  printf(" %d\n", bcd_mip_clamp_auto_level2(nullptr));
}
''')
        # AutoLevel gives 221111112 and 1 for nullptr (check 2): level 2 exactly where it gives 2.
        check(p is not None and p.stdout.strip() == "110000001 0", "the app reads 2 exactly where DXMT's AutoLevel does", (p.stdout if p else err))

print(("PASS" if not failures else "FAILED") + ": single-level BC textures at half size (MADEIRA_MIP_CLAMP_AUTO = 2)")
sys.exit(1 if failures else 0)
