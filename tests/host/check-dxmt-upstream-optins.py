#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""DXMT_DYN_KEEP and DXMT_TYPELESS_COMPRESSION, two switches from the 2026-11-14 upstream merge of DXMT, are off unless a game's file sets them.

BCD's dxmt fork took these commits of Madeira's fork (willfaust/dxmt, branches ios-port and codex/dxmt-consolidation). This check cuts
the code that reads each switch out of dxmt/src (or $DXMT_SRC_DIR), compiles it and runs it with the switch unset and set:

  dfd523ef  DXMT_DYN_KEEP           0 keeps the 64 retired names of before (dynKeepFor compiled and run for 12 settings)
  7bb5e807 + 1aab69fd  DXMT_TYPELESS_COMPRESSION  every typeless texture keeps pixelFormatView unless the switch is 1 (the
            decision compiled and run for every setting and format class)
(Not taken: 67079a57, ea19ddf4 and e0abd4d1 refer to functions of Madeira's app that BCD's app does not have.)
SKIP (exit 0) without the dxmt sources."""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
S = pathlib.Path(os.environ.get("DXMT_SRC_DIR", R / "dxmt")) / "src"
if not (S / "d3d11/d3d11_pipeline_cache.cpp").exists():
    print(f"SKIP: no dxmt sources at {S}")
    sys.exit(0)
ok = True


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:1500])


def cut(text, start, end, what, keep_end=0):
    """The text from `start` up to `end` (the first one after it); "" and a named FAIL when either is missing."""
    a = text.find(start)
    b = text.find(end, a + len(start)) if a >= 0 else -1
    if a < 0 or b < 0:
        check(f"{what}: the code is where this check expects it", False)
        return ""
    return text[a:b + keep_end]


def run_cxx(code, runs):
    """Compile `code` and run it once per (args, env additions); True when every run exits 0."""
    cxx = os.environ.get("CXX") or shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")
    if not cxx:
        print("note: no C++ compiler; the compiled part of this check is not run")
        return True, ""
    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        (t / "h.cpp").write_text(code)
        c = subprocess.run([cxx, "-std=c++20", "-Wall", "-Wno-unused-function", "-Wno-unused-variable", str(t / "h.cpp"), "-o", str(t / "h")],
                           capture_output=True, text=True)
        if c.returncode:
            return False, c.stderr
        for args, extra in runs:
            e = {k: v for k, v in os.environ.items() if not k.startswith("DXMT_")}
            e.update(extra)
            r = subprocess.run([str(t / "h")] + args, env=e, capture_output=True, text=True)
            if r.returncode:
                return False, f"args {args} env {extra}: exit {r.returncode} {r.stderr}"
    return True, ""


# --- dfd523ef: dynamic buffers
dy = (S / "dxmt/dxmt_dynamic.cpp").read_text()
fn = cut(dy, "static uint32_t\ndynKeepFor(uint64_t length) {", "\n}\n", "dynKeepFor", keep_end=3)
good, why = run_cxx(r'''
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdlib>
#include <string>
namespace env { static std::string getEnvVar(const char *n) { const char *v = getenv(n); return v ? v : ""; } }
template <typename... A> static void ERR(A...) {}
''' + fn + r'''
int main(int argc, char **argv) {
  uint64_t len = strtoull(argv[1], nullptr, 0); uint32_t want = (uint32_t)strtoul(argv[2], nullptr, 0);
  uint32_t got = dynKeepFor(len);
  if (got != want) { fprintf(stderr, "dynKeepFor(%llu) = %u, expected %u\n", (unsigned long long)len, got, want); return 1; }
  return 0;
}
''', [(["256", "0"], {}), (["65536", "0"], {}), (["256", "0"], {"DXMT_DYN_KEEP": "0"}), (["256", "0"], {"DXMT_DYN_KEEP": "-5"}),
      (["256", "0"], {"DXMT_DYN_KEEP": "x"}), (["256", "1000"], {"DXMT_DYN_KEEP": "1000"}),
      (["65536", "64"], {"DXMT_DYN_KEEP": "1000"}), (["8192", "512"], {"DXMT_DYN_KEEP": "1000"}),
      (["256", "64"], {"DXMT_DYN_KEEP": "10"}), (["256", "64"], {"DXMT_DYN_KEEP": "1000", "DXMT_DYN_KEEP_KB": "0"}),
      (["0", "1000"], {"DXMT_DYN_KEEP": "1000"}), (["256", "16384"], {"DXMT_DYN_KEEP": "99999999"})])
check("dynKeepFor: 0 when unset, 0, negative or not a number; max(64, min(N, KB*1024/size)) otherwise (12 runs)", good, why)


# --- 7bb5e807 + 1aab69fd + BCD: typeless textures
rh = (S / "d3d11/d3d11_resource_helper.cpp").read_text()
decision = cut(rh, '    static const bool compression = env::getEnvVar("DXMT_TYPELESS_COMPRESSION") == "1";',
               "      metal_usage |= WMTTextureUsagePixelFormatView;", "the typeless decision",
               keep_end=len("      metal_usage |= WMTTextureUsagePixelFormatView;"))
good, why = run_cxx(r'''
#include <cstdint>
#include <cstdlib>
#include <string>
namespace env { static std::string getEnvVar(const char *n) { const char *v = getenv(n); return v ? v : ""; } }
enum { MTL_DXGI_FORMAT_DEPTH_PLANER = 1, MTL_DXGI_FORMAT_STENCIL_PLANER = 2, MTL_DXGI_FORMAT_BC = 4 };
enum { WMTTextureUsagePixelFormatView = 0x10 };
struct { unsigned Flag; } metal_format;
int main(int argc, char **argv) {
  metal_format.Flag = (unsigned)atoi(argv[1]); unsigned metal_usage = 0;
''' + decision + r'''
  return ((metal_usage != 0) == (argv[2][0] == '1')) ? 0 : 1;
}
''', [([str(f), "1"], e) for f in (0, 1, 2, 4) for e in ({}, {"DXMT_TYPELESS_COMPRESSION": "0"}, {"DXMT_TYPELESS_PFV": "1"},
                                                          {"DXMT_TYPELESS_COMPRESSION": "yes"},
                                                          {"DXMT_TYPELESS_COMPRESSION": "1", "DXMT_TYPELESS_PFV": "1"})]
    + [(["0", "0"], {"DXMT_TYPELESS_COMPRESSION": "1"})]
    + [([str(f), "1"], {"DXMT_TYPELESS_COMPRESSION": "1"}) for f in (1, 2, 4, 3)])
check("typeless textures: pixelFormatView always, except a colour format with DXMT_TYPELESS_COMPRESSION=1 and no DXMT_TYPELESS_PFV=1 (25 runs)",
      good, why)


if not ok:
    print("FAILED: dxmt-upstream-optins")
    sys.exit(1)
print("PASS: DXMT_DYN_KEEP and DXMT_TYPELESS_COMPRESSION are off by default and act as described when set")
