#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX's ARM64EC hooks tolerate a thread with no CPU area (night round 2026-11-11, R1 S3 / X1 S1c).

A native ARM64 program of an ARM64EC session (services.exe, cmd.exe, conhost.exe) has TEB->ChpeV2CpuAreaInfo == NULL
(build/ntdll-unix/thread_ios.c: "NOT setting cpu_area"), but the ARM64EC ntdll still calls FEX's NotifyMemoryAlloc/Free/Protect, ...
ResetToConsistentState and ThreadInit for it. Reading `Area->EmulatorData[1]` through NULL gave `[fex-fault] pc=libarm64ecfex.dll+0x113c14
(NotifyMemoryAlloc+0x54) fault-addr=0x38` in QG7MT4, KT9K9S, SCHZWC, DABCAC, 4DRZ3H (Epic GTA V Enhanced), 4TXJW2 (The Escapists), 3012R0.

Checks Module.cpp of the FEX source the ARM64EC module is built from (build/src/fex-xtajit64, tests/host/fex_chain.py): the seven hooks test
HasEmulatorThreadState(), BTCpu64NotifyReadFile reads the thread state only when there is an area, ResetToConsistentState and ThreadInit begin
with the HasCPUArea() guard; the helper code cut from the file and compiled on the host with a fake TEB: the unguarded condition on a thread
without an area dies with SIGSEGV (the defect), the helpers say "no" without touching it, and a thread with an area gets the same answers as
the unguarded condition. The auto-tune rule; CI runs this check.
"""
from pathlib import Path
import re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fex_chain

ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


MARK = "ec-no-cpu-area-v1 madeira-bcd"

wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-notify-nocpuarea.py" in wf)
rules = (root / "build/tools/autotune_rules.py").read_text()
check("auto-tune names the two defects fixed in 652 (fex-notify-no-cpu-area)", '"id": "fex-notify-no-cpu-area"' in rules
      and re.search(r'"id": "fex-notify-no-cpu-area",\s*"lines": \[\],\s*"fixedIn": 652', rules) is not None)

fex = fex_chain.source(root, "ec")
module_rel = "Source/Windows/ARM64EC/Module.cpp"
HOOKS = ["NotifyMemoryAlloc", "NotifyMemoryFree", "NotifyMemoryProtect", "NotifyUnmapViewOfSection", "FlushInstructionCacheHeavy",
         "BTCpu64FlushInstructionCache", "BTCpu64NotifyMemoryDirty"]


def function_text(text, sig_start):
    i = text.index(sig_start)
    return text[i:text.index("\n}\n", i)]


with tempfile.TemporaryDirectory(prefix="madeira-fex-nocpu-") as tmp:
    once = (fex / module_rel).read_text()
    for h in HOOKS:
        f = function_text(once, [l for l in once.splitlines() if re.match(r"void " + h + r"\(", l)][0])
        check(h + " tests HasEmulatorThreadState() and does not ask the area itself",
              "if (!InvalidationTracker || !HasEmulatorThreadState()) {" in f and "GetCPUArea().ThreadState()" not in f)
    f = function_text(once, "void BTCpu64NotifyReadFile(")
    check("BTCpu64NotifyReadFile reads the thread state only when there is an area",
          "auto* ThreadState = HasCPUArea() ? GetCPUArea().ThreadState() : nullptr;" in f)
    for sig in ("NTSTATUS ResetToConsistentState(EXCEPTION_RECORD*", "NTSTATUS ThreadInit() {"):
        f = function_text(once, sig)
        check(sig.split("(")[0] + " begins with the guard",
              f.split("\n")[1].startswith("  if (!HasCPUArea()) {   // " + MARK) and f.split("\n")[2].strip() == "return STATUS_SUCCESS;")

    # the helpers, compiled on the host with a fake TEB
    h0 = once.index("// " + MARK + " (round")
    h1 = once.index("\n}\n", once.index("inline bool HasEmulatorThreadState()")) + 3
    helpers = once[h0:h1]
    s0 = once.index("struct ThreadCPUArea {")
    s1 = once.index("\n};\n", s0) + 4
    harness = r'''
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <csignal>
#include <unistd.h>
#include <sys/wait.h>
namespace FEXCore::Core { struct CpuStateFrame; struct InternalThreadState; }
struct ARM64EC_NT_CONTEXT {};
struct CHPE_V2_CPU_AREA_INFO { uint8_t InSyscallCallback; uint8_t InSimulation; uint64_t EmulatorStackLimit, EmulatorStackBase;
                           ARM64EC_NT_CONTEXT* ContextAmd64; uint64_t EmulatorData[4]; };
struct _TEB { char pad[0x1788]; CHPE_V2_CPU_AREA_INFO* ChpeV2CpuAreaInfo; };
''' + once[s0:s1] + r'''
static _TEB* g_teb;
static inline _TEB* IOSLoadTEB() { return g_teb; }
ThreadCPUArea GetCPUArea() { return ThreadCPUArea(IOSLoadTEB()); }
''' + helpers + r'''
static _TEB teb;
static CHPE_V2_CPU_AREA_INFO area;
static int old_cond_crashes() {
  pid_t p = fork();
  if (p == 0) { signal(SIGSEGV, SIG_DFL); signal(SIGBUS, SIG_DFL); volatile bool v = GetCPUArea().ThreadState() != nullptr; (void)v; _exit(0); }
  int st = 0; waitpid(p, &st, 0);
  return WIFSIGNALED(st);
}
int main() {
  g_teb = &teb;
  teb.ChpeV2CpuAreaInfo = nullptr;
  printf("noarea has=%d state=%d old_crashes=%d\n", HasCPUArea(), HasEmulatorThreadState(), old_cond_crashes());
  teb.ChpeV2CpuAreaInfo = &area;
  area.EmulatorData[1] = 0;
  printf("area-nostate has=%d state=%d old=%d\n", HasCPUArea(), HasEmulatorThreadState(), GetCPUArea().ThreadState() != nullptr);
  area.EmulatorData[1] = 0x1234;
  printf("area-state has=%d state=%d old=%d\n", HasCPUArea(), HasEmulatorThreadState(), GetCPUArea().ThreadState() != nullptr);
  g_teb = nullptr;
  printf("noteb has=%d\n", HasCPUArea());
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
        c = subprocess.run([cc, "-std=c++20", "-DFEX_IOS_HOST=1", "-o", str(exe), str(src)], capture_output=True, text=True)
        check("the helper code compiles on the host", c.returncode == 0, c.stdout + c.stderr)
        if c.returncode == 0:
            out = subprocess.run([str(exe)], capture_output=True, text=True).stdout.splitlines()
            check("without a CPU area: the unguarded condition dies with a signal (the defect); the helpers answer no", out[0] == "noarea has=0 state=0 old_crashes=1", out)
            check("with an area but no thread state: no, and the unguarded condition answers the same", out[1] == "area-nostate has=1 state=0 old=0", out)
            check("with an area and a thread state: yes, and the unguarded condition answers the same", out[2] == "area-state has=1 state=1 old=1", out)
            check("a TEB that cannot be read counts as having an area (has area = yes)", out[3] == "noteb has=1", out)


print("PASS: FEX hooks tolerate a thread with no CPU area" if ok else "FAILED: FEX no-CPU-area guards")
sys.exit(0 if ok else 1)
