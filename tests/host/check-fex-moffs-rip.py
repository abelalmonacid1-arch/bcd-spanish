#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX: MOV moffs records its guest RIP with MADEIRA_FEX_MOFFS_RIP=1 (round 630, agent O3 S9).

Unreal Gold (Y1G0A7, D1D3P2, 43QKTT, EQ6DMS, X3HYP5): FEX's inline self-modifying-code handler resumed in front of each MOV [moffs],EAX store
of the fire texture code and ran the register-only instructions before it a second time.
"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


fex = root / "build/src/fex-xtajit-wow64"
core = fex / "FEXCore/Source/Interface/Core/Core.cpp"
once = core.read_text()

head = "ContextImpl::GenerateIRResult\nContextImpl::GenerateIR(FEXCore::Core::InternalThreadState* Thread, uint64_t GuestRIP"
helper = once[once.index("static bool MadeiraMoffsRip("):once.index(head)]

check("MadeiraMoffsRip() is found in front of GenerateIR", helper)
if helper:
    harness = r'''
#include <cstdint>
#include <cstdio>
#include <cstdlib>
namespace FEXCore { namespace X86Tables {
namespace InstFlags { constexpr uint64_t FLAGS_MEM_OFFSET = (1ULL << 9); constexpr uint64_t FLAGS_DEBUG_MEM_ACCESS = (1ULL << 2); }
struct X86InstInfo { const char* Name; uint64_t Flags; };
} }
namespace LogMan { namespace Msg { template <typename... A> void IFmt(const char* f, A...) { std::printf("LOG %s\n", f); } } }
''' + helper + r'''
int main() {
  using namespace FEXCore::X86Tables;
  X86InstInfo moffs {"MOV", InstFlags::FLAGS_MEM_OFFSET | (1ULL << 11)};
  X86InstInfo other {"ADD", InstFlags::FLAGS_DEBUG_MEM_ACCESS};
  int a = MadeiraMoffsRip(&moffs), b = MadeiraMoffsRip(&other), c = MadeiraMoffsRip(nullptr), d = MadeiraMoffsRip(&moffs);
  std::printf("moffs=%d other=%d null=%d again=%d\n", a, b, c, d);
  return 0;
}
'''
    cxx = shutil.which("c++") or shutil.which("clang++")
    if not cxx:
        print("skip: no C++ compiler for the helper part")
    else:
        with tempfile.TemporaryDirectory(prefix="madeira-fex-moffs-h-") as tmp:
            src, exe = Path(tmp) / "t.cpp", Path(tmp) / "t"
            src.write_text(harness)
            b = subprocess.run([cxx, "-std=c++20", "-Wall", "-Werror", str(src), "-o", str(exe)], capture_output=True, text=True)
            check("the helper builds on the host: " + b.stderr[-600:], b.returncode == 0)
            if b.returncode == 0:
                outs = {}
                for value in (None, "0", "10", "", "1"):
                    env = {k: v for k, v in os.environ.items() if k != "MADEIRA_FEX_MOFFS_RIP"}
                    if value is not None:
                        env["MADEIRA_FEX_MOFFS_RIP"] = value
                    outs[value] = subprocess.run([str(exe)], capture_output=True, text=True, env=env).stdout
                check("unset, 0, 10 or empty: nothing is marked and nothing is said",
                      all(outs[v] == "moffs=0 other=0 null=0 again=0\n" for v in (None, "0", "10", "")), outs)
                check('"1": the MOV moffs rows only, and one "[fex-moffs]" line',
                      outs["1"] == "LOG [fex-moffs] MADEIRA_FEX_MOFFS_RIP=1: MOV moffs instructions record their guest RIP\n"
                                   "moffs=1 other=0 null=0 again=1\n", outs["1"])

print("PASS: MOV moffs records its guest RIP with MADEIRA_FEX_MOFFS_RIP=1" if ok else "FAILED: FEX moffs RIP")
sys.exit(0 if ok else 1)
