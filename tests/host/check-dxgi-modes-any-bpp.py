#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""DXMT IDXGIOutput display mode lists with any bits per pixel (opt-in: env.DXMT_MODE_LIST_ANY_BPP = 1; night round 2026-11-11,
M14 = A1 S6 step 2, Crash Bandicoot N. Sane Trilogy).

The game takes the last element of an empty vector of display modes; DXMT's GetDisplayModeList1 lists no mode for a format whose bits per pixel
(GetMonitorFormatBpp: 64 for R16G16B16A16_FLOAT) differ from the monitor's modes' (BCD's list is 32 bpp). dxgi-src.dll is built from
build/src/dxmt-dxgi-src (build/pins.txt), whose src/dxgi/dxgi_output.cpp carries the change.
"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]


def worktree(name):
    wt = root / "build/src" / name
    if not (wt / "src").is_dir():
        subprocess.run(["bash", str(root / "tools/src.sh"), name], check=True, capture_output=True)
    return wt


dxmt = worktree("dxmt-dxgi-src")
out_cpp = dxmt / "src/dxgi/dxgi_output.cpp"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1200]) if (detail and not cond) else ""))
    ok &= bool(cond)


with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    cpp = out_cpp
    src = cpp.read_text()
    a = src.index("// Skip modes with incompatible formats")
    block = src[a:src.index("if (pDesc != nullptr) {", a)]
    prog = r'''
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <sstream>
#include <string>
#include <vector>
enum DXGI_FORMAT : unsigned { DXGI_FORMAT_R8G8B8A8_UNORM = 28, DXGI_FORMAT_R10G10B10A2_UNORM = 24, DXGI_FORMAT_R16G16B16A16_FLOAT = 10 };
struct WsiMode { unsigned width, height, bitsPerPixel; bool interlaced = false; };
namespace env { std::string getEnvVar(const char *n) { const char *v = getenv(n); return v ? v : ""; } }
namespace str { template <typename... A> std::string format(const A &...a) { std::stringstream s; (s << ... << a); return s.str(); } }
struct Logger { static void warn(const std::string &m) { std::printf("WARN %s\n", m.c_str()); } };
static unsigned GetMonitorFormatBpp(DXGI_FORMAT f) { return f == DXGI_FORMAT_R16G16B16A16_FLOAT ? 64 : 32; }
static unsigned list(DXGI_FORMAT EnumFormat, const std::vector<WsiMode> &modes) {
  unsigned listed = 0;
  for (auto devMode : modes) {
      ''' + block.rstrip() + r'''
      listed++;
  }
  return listed;
}
int main() {
  std::vector<WsiMode> modes = {{640, 480, 32}, {800, 600, 32}, {1320, 2868, 32}, {1280, 720, 32}};
  std::printf("rgba=%u fp16=%u r10=%u\n", list(DXGI_FORMAT_R8G8B8A8_UNORM, modes), list(DXGI_FORMAT_R16G16B16A16_FLOAT, modes), list(DXGI_FORMAT_R10G10B10A2_UNORM, modes));
  std::vector<WsiMode> mixed = {{640, 480, 32}, {800, 600, 64}};
  std::printf("mixed: rgba=%u fp16=%u\n", list(DXGI_FORMAT_R8G8B8A8_UNORM, mixed), list(DXGI_FORMAT_R16G16B16A16_FLOAT, mixed));
  return 0;
}
'''
    cc = shutil.which("clang++") or shutil.which("c++")
    (t / "m.cpp").write_text(prog)
    b = subprocess.run([cc, "-std=c++20", "-w", "-o", str(t / "m"), str(t / "m.cpp")], capture_output=True, text=True) if cc else None
    if b is None or b.returncode != 0:
        check("the filter compiles on the host", False, b.stderr if b else "no C++ compiler")
    else:
        def go(val):
            env = {k: v for k, v in os.environ.items() if k != "DXMT_MODE_LIST_ANY_BPP"}
            if val is not None:
                env["DXMT_MODE_LIST_ANY_BPP"] = val
            return subprocess.run([str(t / "m")], capture_output=True, text=True, env=env).stdout
        off, zero, on = go(None), go("0"), go("1")
        check("key unset or 0: an FP16 request lists nothing for a 32 bpp monitor (as before), 32-bit formats list every mode, nothing is logged",
              "rgba=4 fp16=0 r10=4" in off and "mixed: rgba=1 fp16=1" in off and off == zero and "WARN" not in off, off)
        check("key on: the FP16 request lists every mode (the requested format's mode list stays complete), 32-bit formats are unchanged",
              "rgba=4 fp16=4 r10=4" in on and "mixed: rgba=2 fp16=2" in on, on)
        check("key on: the first four admitted modes are logged with the format, the wanted bits, the mode and its bits",
              on.count("WARN [dxgi-modes] madeira-bcd any-bpp #") == 4 and "#1: format 10 wants 64 bpp, the monitor's 640x480 mode has 32: listed" in on
              and "#4: format 10 wants 64 bpp, the monitor's 1280x720 mode has 32: listed" in on, on)

print("PASS: DXGI any-bpp display mode lists" if ok else "FAILED: DXGI any-bpp display mode lists")
sys.exit(0 if ok else 1)
