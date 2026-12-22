#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX ARM64EC: an exit that re-enters the torn-down emulator ends the process (round 630, agent A2 S18).

Enshrouded (PG716Q, 0CAY0F, 2TKD32, build 626) compiled a decommitted host page for ever after LdrShutdownProcess had torn FEX down.

Checks Core.cpp of the FEX source the ARM64EC module is built from (build/src/fex-xtajit64): the declarations sit at file scope right
before ContextImpl::CompileBlock, the stop is the first thing inside the host-address gate and only under FEX_IOS_HOST and _WIN32. The
stop block, cut from the file and compiled on the host with stub RtlDllShutdownInProgress/NtTerminateProcess/LogMan: outside a
shutdown 1,000 hits end nothing; in a shutdown the first hit ends the process once with 0xC000010A and logs one line, and later hits
end nothing more (round 660: Football Manager 27's spin reached the gate once and then ran its block from the cache, 06G98C). CI runs
this check.
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


sys.path.insert(0, str(root / "tests/host"))
import fex_chain

core = fex_chain.source(root, "ec") / "FEXCore/Source/Interface/Core/Core.cpp"

wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-exit-runaway.py" in wf)

with tempfile.TemporaryDirectory(prefix="madeira-fex-runaway-") as tmp:
    tree = Path(tmp)
    once = core.read_text()
    head = "uintptr_t ContextImpl::CompileBlock(FEXCore::Core::CpuStateFrame* Frame, uint64_t GuestRIP, uint64_t MaxInst) {"
    decl = once[:once.index(head)]
    check("the declarations are at file scope right before CompileBlock, only for the iOS Windows build",
          decl.rstrip().endswith("#endif") and decl[decl.rindex("#if defined(FEX_IOS_HOST) && defined(_WIN32)"):].count("extern \"C\"") == 2
          and 'extern "C" unsigned char RtlDllShutdownInProgress(void);' in decl[decl.rindex("#if defined(FEX_IOS_HOST)"):])
    fn = once[once.index(head):]
    gate = fn.index("  if (GuestRIP >= 0x7400000000ULL || RIPInFEXCodeBuffer) {")
    block = fn[gate:fn.index("    static uint32_t BogusRIPCount = 0;", gate)]
    check("the stop is the first thing inside the host-address gate, under FEX_IOS_HOST and _WIN32",
          block.count("\n") > 5 and block.split("\n")[1] == "#if defined(FEX_IOS_HOST) && defined(_WIN32)"
          and block.rstrip().endswith("#endif")
          and "if ((GuestRIP >= 0x7c00000000ULL || RIPInFEXCodeBuffer) && RtlDllShutdownInProgress()) {" in block)
    stop = block[block.index("#if defined(FEX_IOS_HOST) && defined(_WIN32)\n") + len("#if defined(FEX_IOS_HOST) && defined(_WIN32)\n"):block.rindex("#endif")]
    harness = r'''
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
static bool g_shutdown;
static int g_ends, g_logs;
static int32_t g_status;
extern "C" unsigned char RtlDllShutdownInProgress(void) { return g_shutdown; }
extern "C" int32_t NtTerminateProcess(void*, int32_t s) { g_ends++; g_status = s; return 0; }
namespace LogMan { namespace Msg { template <typename... A> void EFmt(const char*, A...) { g_logs++; } } }
static void gate(uint64_t GuestRIP, bool RIPInFEXCodeBuffer = false) {
''' + stop + r'''
}
int main() {
  for (int i = 0; i < 1000; i++) gate(0x7c2be10000ull);
  if (g_ends || g_logs) { std::puts("FAIL: outside a shutdown the gate ended the process"); return 1; }
  g_shutdown = true;
  gate(0x742be10000ull, false);
  if (g_ends || g_logs) { std::puts("FAIL: a 0x74..0x7b guest DLL address ended the process"); return 1; }
  /* the counter is shared: the 1,000 hits above did not count (the stop counts only while the loader shuts down); one hit in a
   * shutdown is enough (v2, round 660: a spin that runs its block from the cache reaches the gate once) */
  gate(0x7c2be10000ull);
  if (g_ends != 1 || g_status != (int32_t)0xC000010A || g_logs != 1) { std::printf("FAIL: ends=%d status=%x logs=%d\n", g_ends, g_status, g_logs); return 1; }
  for (int i = 0; i < 100; i++) gate(0x7c2be10000ull);
  if (g_ends != 1 || g_logs != 1) { std::puts("FAIL: more than one end"); return 1; }
  std::puts("ok: no end outside a shutdown; in one, the first hit ends the process once with STATUS_PROCESS_IS_TERMINATING");
  return 0;
}
'''
    cxx = shutil.which("c++") or shutil.which("clang++")
    if cxx:
        src = tree / "t.cpp"
        exe = tree / "t"
        src.write_text(harness)
        bld = subprocess.run([cxx, "-std=c++20", "-Wall", "-Werror", str(src), "-o", str(exe)], capture_output=True, text=True)
        check("the stop block builds on the host: " + bld.stderr[-600:], bld.returncode == 0)
        if bld.returncode == 0:
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            print(run.stdout, end="")
            check("the stop block's behaviour", run.returncode == 0, run.stdout + run.stderr)
    else:
        print("skip: no C++ compiler for the behaviour part")

print("PASS: an exit that re-enters the torn-down emulator ends the process" if ok else "FAILED: FEX exit-runaway stop")
sys.exit(0 if ok else 1)
