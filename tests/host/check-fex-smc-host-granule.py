#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
"""env.MADEIRA_FEX_SMC_HOST_GRANULE=1: FEX's write trap on self-modifying code works on 16 KB host pages.

iOS protects 16 KB at a time and a host page is writable when any of its four 4 KB guest pages is, so a trap on one guest
page has no effect beside a writable one. Compiles the trap's code from InvalidationTracker.cpp of both FEX modules
(build/src/fex-xtajit64 and fex-xtajit-wow64) over a model of such a host.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

HARNESS = r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <shared_mutex>
#include <utility>
#include <vector>
using ULONG = uint32_t; using SIZE_T = uint64_t;
namespace FEXCore::Utils { constexpr uint64_t FEX_PAGE_SIZE = 4096; constexpr uint64_t FEX_PAGE_MASK = ~(FEX_PAGE_SIZE - 1); }
namespace FEXCore::Core { struct InternalThreadState; }
namespace LogMan::Msg { template<typename... A> void EFmt(A&&...) {} }
constexpr uint64_t Base = 0x700010000;
constexpr ULONG RO = 0x20, RW = 0x40;
static ULONG Pages[8];
static int NtCurrentProcess() { return 0; }
static void NtProtectVirtualMemory(int, void** Address, SIZE_T* Size, ULONG Prot, ULONG*) {
  const uint64_t Begin = reinterpret_cast<uint64_t>(*Address) & ~4095ull, End = (reinterpret_cast<uint64_t>(*Address) + *Size + 4095) & ~4095ull;
  for (uint64_t P = Begin; P < End; P += 4096) { assert(P >= Base && P < Base + sizeof(Pages) / 4 * 4096); Pages[(P - Base) / 4096] = Prot; }
}
static bool HostWritable(uint64_t Address) {
  const auto First = (Address - Base) / 0x4000 * 4;
  return std::any_of(Pages + First, Pages + First + 4, [](ULONG P) { return P == RW; });
}
struct IntervalList {
  struct Result { bool Enclosed; uint64_t Size; };
  Result Query(uint64_t A) const { return A >= Base && A < Base + 0x8000 ? Result {true, Base + 0x8000 - A} : Result {false, 0}; }
};
struct Context { std::shared_mutex M; std::shared_mutex& GetCodeInvalidationMutex() { return M; } };
class InvalidationTracker {
public:
  bool HandleRWXAccessViolation(FEXCore::Core::InternalThreadState* Thread, uint64_t HostPc, uint64_t FaultAddress, bool* HotPage);
  bool IsHotSMCPage(uint64_t Address) const;
  bool ProtectRWXIntervalsInternal(uint64_t Address, uint64_t Size, bool ForWriteLocked);
  void InvalidateIntervalInternalLocked(uint64_t Address, uint64_t Size) { Invalidated.push_back({Address, Size}); }
  bool CountSMCWriteFault(uint64_t) { return false; }
  void DetectMonoBackpatcherBlock(FEXCore::Core::InternalThreadState*, uint64_t) {}
  ULONG GetTrapProt(uint64_t) const { return RO; }
  ULONG GetUntrapProt(uint64_t) const { return RW; }
  Context CTX; std::shared_mutex IntervalsLock; IntervalList RWXIntervals;
  bool SMCDetectionDisabled = false; uint32_t HotPageThreshold = 0;
  std::atomic<uint64_t> HotPages[64] {}; std::atomic<uint32_t> HotPagesUsed {0};
  std::vector<std::pair<uint64_t, uint64_t>> Invalidated;
};
@CODE@
int main(int argc, char**) {
  const bool On = argc > 1;
  const uint64_t Code = Base + 0x5000;           // the second guest page of the second host page
  for (auto& P : Pages) P = RW;
  InvalidationTracker T;
  T.ProtectRWXIntervalsInternal(Code + 0x10, 0x20, false);
  assert(HostWritable(Base));                    // the other host page is left alone
  assert(HostWritable(Code) == !On);             // off: a writable neighbour keeps the trap from working
  if (On) {
    bool Hot = false;
    assert(T.HandleRWXAccessViolation(nullptr, 0, Code + 0x18, &Hot) && !Hot);
    assert(HostWritable(Code));
    assert((T.Invalidated == std::vector<std::pair<uint64_t, uint64_t>> {{Base + 0x4000, 0x4000}}));
    T.HotPages[0] = Code; T.HotPagesUsed = 1;    // a hot page keeps its whole host page writable
    assert(T.IsHotSMCPage(Base + 0x7000) && !T.IsHotSMCPage(Base + 0x3000));
    T.ProtectRWXIntervalsInternal(Code, 1, false);
    assert(HostWritable(Code));
  }
}
'''


def function(source, signature):
    start = source.index(signature)
    return source[start:source.index("\n}\n", start) + 3]


for name in ("fex-xtajit64", "fex-xtajit-wow64"):
    source = (ROOT / "build/src" / name / "Source/Windows/Common/InvalidationTracker.cpp").read_text()
    start = source.rindex("#ifdef FEX_IOS_HOST", 0, source.index("static bool SMCHostGranuleEnabled()"))
    code = source[start:source.index("static bool ProtHasExec(")] + "".join(function(source, s) for s in (
        "bool InvalidationTracker::HandleRWXAccessViolation(",
        "bool InvalidationTracker::IsHotSMCPage(",
        "bool InvalidationTracker::ProtectRWXIntervalsInternal("))
    with tempfile.TemporaryDirectory() as directory:
        cpp, exe = Path(directory, "t.cpp"), Path(directory, "t")
        cpp.write_text(HARNESS.replace("@CODE@", code))
        subprocess.run(["c++", "-std=c++20", "-g", "-DFEX_IOS_HOST=1", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        str(cpp), "-o", str(exe)], check=True)
        env = {k: v for k, v in os.environ.items() if k != "MADEIRA_FEX_SMC_HOST_GRANULE"}
        subprocess.run([str(exe)], env=env, check=True)
        subprocess.run([str(exe), "on"], env=dict(env, MADEIRA_FEX_SMC_HOST_GRANULE="1"), check=True)
    print(f"PASS: {name}: off as before; on, the trap covers and invalidates the 16 KB host page")
