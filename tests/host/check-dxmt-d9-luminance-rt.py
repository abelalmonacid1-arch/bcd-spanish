#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Direct3D 9 luminance render targets, opt-in (dxmt e82c8646 + 3d62913b by 125hz, willfaust/dxmt#55, Madeira #575;
BCD: off unless env.MADEIRA_D3D9_LUMINANCE_RT = 1); DXMT's Direct3D 9 frontend source, no device.

An anti-aliasing mod in a 32-bit game (Send Log CZ4R49, build 634, a copy started from the library) asks for D3DFMT_L8 render
targets, DXMT refuses them ("CreateTexture: format 50 not render-target-capable") and the game's threads park for good. The storage of
L8 / A8L8 / L16 (R8Unorm / RG8Unorm / R16Unorm) is colour-renderable on every Metal GPU, so isColorRTFormat() may accept
them. isColorRTFormat() also decides CheckDeviceFormat's RENDERTARGET and AUTOGENMIPMAP answers, CheckDepthStencilMatch
and the three create gates, so upstream's default-on would change what every Direct3D 9 game that probes L8 is told: BCD
makes it opt-in.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
dxmt = Path(os.environ.get("DXMT_SRC_DIR", root / "dxmt"))
d9 = dxmt / "src/d3d9"
inc_dx = dxmt / "include/native/directx"
inc_win = dxmt / "include/native/windows"
failures = []


def check(what, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)[:2000]) if detail and not cond else ""))
    if not cond:
        failures.append(what)


def cut(text, a, b):
    i = text.index(a)
    return text[i:text.index(b, i) + len(b)]


if not (d9 / "d3d9_format.cpp").is_file() or not (inc_dx / "d3d9.h").is_file():
    print("FAILED: D3D9 luminance render targets: no dxmt checkout with the Direct3D headers (dxmt/ or DXMT_SRC_DIR)")
    sys.exit(1)

fmt = (d9 / "d3d9_format.cpp").read_text()
itf = (d9 / "d3d9_interface.cpp").read_text()

# ---- 1. source
rt = cut(fmt, "bool\nisColorRTFormat(D3DFORMAT format) {", "\n}\n")
lum = re.search(r"\n(  // Luminance formats as render targets:.*?\n  case D3DFMT_L8:\n  case D3DFMT_A8L8:\n  case D3DFMT_L16: \{\n.*?\n  \}\n)", rt, re.S)
if lum is None:
    print("FAILED: D3D9 luminance render targets: pin the dxmt fork at the commits that carry it")
    sys.exit(1)
case = lum.group(1)


# ---- 2 + 3. the compiled harness
cxx = os.environ.get("CXX") or shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")
before_rt = rt.replace(case, "\n", 1).replace("bool\nisColorRTFormat(", "bool\nisColorRTFormatBefore(", 1)
float_fn = cut(fmt, "bool\nIsFloatColorFormat(D3DFORMAT format) {", "\n}\n")
probe = cut(itf, "MTLD3D9Interface::CheckDeviceFormatConversionProbe(", "\n}\n")
body = probe[probe.index("  // wined3d short-circuits the same-format case"):]
lam = ("  const auto simple_rgb = [](D3DFORMAT f) {\n"
       "    return isColorRTFormat(f) && f != D3DFMT_L8 && f != D3DFMT_A8L8 && f != D3DFMT_L16;\n  };\n")
before_body = body.replace(lam, "", 1).replace("simple_rgb(", "isColorRTFormatBefore(")
known = sorted(set(int(m) for m in re.findall(r"D3DFMT_\w+\s*=\s*(\d+),", (inc_dx / "d3d9types.h").read_text())) |
               set(range(256)))
fourcc = re.findall(r"D3DFMT_(\w+)\s*=\s*MAKEFOURCC\('(.)', '(.)', '(.)', '(.)'\)", (inc_dx / "d3d9types.h").read_text())
fourcc_vals = [ord(a) | ord(b) << 8 | ord(c) << 16 | ord(d) << 24 for _, a, b, c, d in fourcc]
check("the Direct3D 9 header lists the FOURCC formats the probe set takes", len(fourcc_vals) >= 10, len(fourcc_vals))
formats = known + fourcc_vals
if not cxx:
    print("SKIP: no C++ compiler for the compiled part")
else:
    harness = r'''
#include "d3d9.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
namespace env { static std::string getEnvVar(const char *n) { const char *v = getenv(n); return v ? std::string(v) : std::string(); } }
namespace dxmt {
''' + rt + "\n" + before_rt + "\n" + float_fn + "\n" + \
        "static HRESULT probeNow(D3DFORMAT SourceFormat, D3DFORMAT TargetFormat) {\n" + body + "\n" + \
        "static HRESULT probeBefore(D3DFORMAT SourceFormat, D3DFORMAT TargetFormat) {\n" + before_body + "\n" + r'''
} // namespace dxmt
using namespace dxmt;
static const unsigned formats[] = { ''' + ", ".join("%#xu" % f for f in formats) + r''' };
int main(int argc, char **argv) {
  /* rt: one line per format "<fmt> <now> <before>"; conv: the pairs where the probe now differs from before */
  if (argc > 1 && !strcmp(argv[1], "rt")) {
    for (unsigned f : formats) printf("%u %d %d\n", f, isColorRTFormat((D3DFORMAT)f) ? 1 : 0, isColorRTFormatBefore((D3DFORMAT)f) ? 1 : 0);
    return 0;
  }
  unsigned diff = 0, pairs = 0;
  for (unsigned s : formats) for (unsigned t : formats) {
    pairs++;
    if (probeNow((D3DFORMAT)s, (D3DFORMAT)t) != probeBefore((D3DFORMAT)s, (D3DFORMAT)t)) { if (diff++ < 8) printf("differs %u -> %u\n", s, t); }
  }
  printf("pairs %u differ %u\n", pairs, diff);
  return diff ? 1 : 0;
}
'''
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "h.cpp").write_text(harness)
        exe = t / "h"
        flags = ["-std=c++20", "-O1", "-w", f"-I{inc_dx}", f"-I{inc_win}", f"-I{dxmt / 'include'}"]
        b = subprocess.run([cxx, *flags, "-o", str(exe), str(t / "h.cpp")], capture_output=True, text=True)
        check("the cut-out format gate and conversion probe compile on the host", b.returncode == 0, b.stderr[-2500:])
        if b.returncode == 0:
            lumset = {50, 51, 81}   # D3DFMT_L8, D3DFMT_A8L8, D3DFMT_L16

            def run(value, *args):
                envv = {k: v for k, v in os.environ.items() if k != "MADEIRA_D3D9_LUMINANCE_RT"}
                if value is not None:
                    envv["MADEIRA_D3D9_LUMINANCE_RT"] = value
                return subprocess.run([str(exe), *args], capture_output=True, text=True, env=envv, timeout=120)

            for value in (None, "", "0", "true", "2", " 1", "1"):
                r = run(value, "rt")
                rows = [tuple(int(x) for x in line.split()) for line in r.stdout.split("\n") if line.strip()]
                changed = {f for f, now, before in rows if now != before}
                want = lumset if value == "1" else set()
                label = "(unset)" if value is None else repr(value)
                check(f"MADEIRA_D3D9_LUMINANCE_RT={label}: isColorRTFormat() differs from before for {sorted(want) or 'no format'} "
                      f"({len(rows)} formats)",
                      r.returncode == 0 and len(rows) == len(formats) and changed == want
                      and all(now == 1 for f, now, before in rows if f in want), (sorted(changed), r.stderr[-400:]))
            for value in (None, "1"):
                r = run(value, "conv")
                label = "(unset)" if value is None else repr(value)
                check(f"MADEIRA_D3D9_LUMINANCE_RT={label}: CheckDeviceFormatConversion answers every pair as before", r.returncode == 0,
                      r.stdout[-800:] + r.stderr[-400:])

print("FAILED: D3D9 luminance render targets" if failures else "PASS: D3D9 luminance render targets")
sys.exit(1 if failures else 0)
