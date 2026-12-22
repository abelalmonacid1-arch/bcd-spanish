#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX ARM64EC: ThreadTerm clears the CPU area's emulator slots once the thread state is destroyed (night round 2026-11-11, X1 S5).

Splinter Cell Conviction (2QWXFW, build 634): after `[thr-term] rev=ml435 deinit` an exception on the same thread reached ResetToConsistentState, found
the CPU area still naming the destroyed InternalThreadState and called CPUBackend::IsAddressInCodeBuffer on it (`[fex-fault] pc=libarm64ecfex.dll+0x1d1e4
... fault-addr=0x97fff5daaa1303e8`, freed memory holding code bytes). The guard `if (!CPUArea.ThreadState()) return STATUS_SUCCESS;` is meant for a thread
without a state.

Checks, in Source/Windows/ARM64EC/Module.cpp of the ARM64EC module source (build/src/fex-xtajit64, build/pins.txt): inside ThreadTerm, right after
CTX->DestroyThread(ThreadState) and before the stack is freed, the two slots are cleared, and ThreadTerm's own local copy of the state is still used
before that; ThreadCPUArea (cut from Module.cpp) compiled on the host with a fake CPU area: before the clearing the slot still names the destroyed state,
after it the ResetToConsistentState test `!CPUArea.ThreadState()` is true. The auto-tune rule; CI runs this check.
"""
from pathlib import Path
import re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


MARK = "threadterm-clear-area-v1 madeira-bcd"
wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-threadterm-clear-area.py" in wf)
rules = (root / "build/tools/autotune_rules.py").read_text()
check("auto-tune names the fix (fex-threadterm-stale-state, fixedIn 652)", re.search(r'"id": "fex-threadterm-stale-state",\s*"lines": \[\],\s*"fixedIn": 652', rules) is not None)

module = root / "build/src/fex-xtajit64/Source/Windows/ARM64EC/Module.cpp"
once = module.read_text()
check("the change is in Module.cpp once", once.count(MARK) == 1)
with tempfile.TemporaryDirectory(prefix="madeira-fex-ttclear-") as tmp:
        i = once.index("NTSTATUS ThreadTerm(HANDLE Thread, LONG ExitCode) {")
        fn = once[i:once.index("\n}\n", i)]
        k = fn.index("  CTX->DestroyThread(ThreadState);\n")
        tail = fn[k:]
        check("the two slots are cleared right after DestroyThread; nothing else sits between them",
              tail.startswith("  CTX->DestroyThread(ThreadState);\n  // " + MARK) and "\n".join(tail.splitlines()[3:6]) ==
              "  CPUArea.ThreadState() = nullptr;\n  CPUArea.StateFrame() = nullptr;\n  ::VirtualFree(reinterpret_cast<void*>(CPUArea.EmulatorStackLimit()), 0, MEM_RELEASE);")
        check("the clearing sits right after DestroyThread and before the emulator stack is freed; ThreadTerm keeps using its local ThreadState copy before it",
              tail.index("CPUArea.ThreadState() = nullptr;") < tail.index("CPUArea.StateFrame() = nullptr;") < tail.index("::VirtualFree(reinterpret_cast<void*>(CPUArea.EmulatorStackLimit())")
              and "CPUArea.ThreadState()->ThreadStats" in fn[:k]
              and "CPUArea.ThreadState()" not in "\n".join(l for l in tail.splitlines() if not l.strip().startswith("//")).replace("CPUArea.ThreadState() = nullptr;", ""))
        # the slots on a fake CPU area
        s0 = once.index("struct ThreadCPUArea {")
        s1 = once.index("\n};\n", s0) + 4
        harness = r'''
#include <cstdint>
#include <cstdio>
namespace FEXCore::Core { struct CpuStateFrame; struct InternalThreadState; }
struct ARM64EC_NT_CONTEXT {};
struct CHPE_V2_CPU_AREA_INFO { uint8_t InSyscallCallback; uint8_t InSimulation; uint64_t EmulatorStackLimit, EmulatorStackBase; ARM64EC_NT_CONTEXT* ContextAmd64; uint64_t EmulatorData[4]; };
struct _TEB { char pad[0x1788]; CHPE_V2_CPU_AREA_INFO* ChpeV2CpuAreaInfo; };
''' + once[s0:s1] + r'''
int main() {
  static _TEB teb; static CHPE_V2_CPU_AREA_INFO area;
  teb.ChpeV2CpuAreaInfo = &area;
  const ThreadCPUArea CPUArea(&teb);
  area.EmulatorData[1] = 0x7c0000a000;   // the thread state (destroyed by CTX->DestroyThread)
  area.EmulatorData[0] = 0x7c0000a140;
  std::printf("before guard-bails=%d\n", !CPUArea.ThreadState() ? 1 : 0);
  CPUArea.ThreadState() = nullptr;
  CPUArea.StateFrame() = nullptr;
  std::printf("after guard-bails=%d frame=%d\n", !CPUArea.ThreadState() ? 1 : 0, CPUArea.StateFrame() == nullptr ? 1 : 0);
  return 0;
}
'''
        cc = shutil.which("clang++") or shutil.which("c++")
        if not cc:
            print("skip: no host C++ compiler")
        else:
            src = Path(tmp) / "h.cpp"
            exe = Path(tmp) / "h"
            src.write_text(harness)
            c = subprocess.run([cc, "-std=c++20", "-o", str(exe), str(src)], capture_output=True, text=True)
            check("ThreadCPUArea (cut from Module.cpp) compiles on the host", c.returncode == 0, c.stdout + c.stderr)
            if c.returncode == 0:
                out = subprocess.run([str(exe)], capture_output=True, text=True).stdout.splitlines()
                check("before the clearing the destroyed state is still named (the ResetToConsistentState guard does not bail: the defect); after it the guard bails",
                      out == ["before guard-bails=0", "after guard-bails=1 frame=1"], out)


print("PASS: FEX ThreadTerm clears the CPU area" if ok else "FAILED: FEX ThreadTerm CPU area")
sys.exit(0 if ok else 1)
