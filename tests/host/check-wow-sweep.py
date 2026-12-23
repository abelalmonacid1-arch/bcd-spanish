#!/usr/bin/env python3
# Modified by BCD 2026-12-17 to check both the 2607 and 2612 native interfaces.
"""Production-source regression for WOW64 syscall parking; no Wine, FEX JIT or guest runs.

On a device, a desktop client's 32-bit processes kept 30 code-buffer generations
(720 MB of the 896 MB pool) alive, because a WOW64 thread blocked in a syscall has a return
address into its generation and the code-buffer sweeper never saw WOW64 threads. A thread then
died at the out-of-pool fault holding FEX's shared lock and the process hung.

Compiles the production IosWowPark/IosWowUnpark/IosWowSyscallC against a fake sweeper and
nested callbacks.
"""
from pathlib import Path
import subprocess, tempfile
root = Path(__file__).resolve().parents[2]
mod = (root / "FEX/Source/Windows/WOW64/Module.cpp").read_text()

frame_only = "void HandleSyscall(FEXCore::Core::CpuStateFrame* Frame) override" in mod

# ---- Behaviour of the production parking code
td = mod[mod.index("struct FrontendThreadData {"):mod.index("class WowSyscallHandler;")]
park = mod[mod.index("static bool IosWowSweepEnabled()"):mod.index("// Returns the HOST address of the 32-bit TEB")]
resume = mod[mod.index("struct IosSyscallResume {"):mod.index("// Same arguments as SyscallHandler::HandleSyscall")]
code = r"""
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cassert>
#include <functional>
// A new scratch member in FrontendThreadData. The parking code must not use it.
struct EXCEPTION_RECORD {};
namespace LogMan::Msg { template <typename... T> void EFmt(const char*, T...) { std::fputs("log\n", stderr); } }
namespace FEXCore::Core {
  struct InternalThreadState { void* FrontendPtr; };
  struct JITPointers { uint64_t DispatcherLoopTopFillSRA; };
  struct CPUState { uint64_t rip; };
  struct CpuStateFrame { CPUState State; uint64_t ReturningStackLocation; uint64_t InSyscallInfo; JITPointers Pointers; };
}
namespace FEXCore::HLE {
  struct SyscallArguments {};
  struct SyscallHandler { virtual uint64_t HandleSyscall(FEXCore::Core::CpuStateFrame*, SyscallArguments*) = 0; };
}
""" + td + r"""
static FEXCore::Core::InternalThreadState g_thread;
struct TLSStub { FEXCore::Core::InternalThreadState* ThreadState() const { return &g_thread; } };
static TLSStub GetTLS() { return {}; }
static FrontendThreadData* GetFrontendThreadData(FEXCore::Core::InternalThreadState* T) { return static_cast<FrontendThreadData*>(T->FrontendPtr); }
extern "C" uint64_t IosCodeBufferSweepGate;
uint64_t IosCodeBufferSweepGate = 0;
""" + park.replace('__asm volatile("yield");', '').replace('extern "C" void IosSweepRegisterThreadEx', 'static void Unused1').replace('extern "C" void IosSweepUnregisterThread', 'static void Unused2').replace('extern "C" uint64_t IosCodeBufferSweepGate;', '') + resume.replace("FEXCore::Core::CpuStateFrame* Frame,\n", "FEXCore::Core::CpuStateFrame* Frame,\n").replace("struct Frame_", "FEXCore::Core::CpuStateFrame") + r"""
static void Unused1(FEXCore::Core::InternalThreadState*, volatile uint8_t*, volatile uint8_t*) {}
static void Unused2(FEXCore::Core::InternalThreadState*) {}
// A fake handler: HandleSyscallImpl's park/unpark around the "blocking call", with a sweeper
// that moves the thread whenever it sees it parked, and optional nested callbacks.
struct Handler : FEXCore::HLE::SyscallHandler {
  std::function<void()> Blocking;
  uint64_t HandleSyscall(FEXCore::Core::CpuStateFrame* F, FEXCore::HLE::SyscallArguments*) override {
    auto* TD = GetFrontendThreadData(&g_thread);
    IosWowPark(TD);
    if (Blocking) Blocking();
    IosWowUnpark(TD);
    return 0;
  }
};
static int sweeps_moved;
static void sweep(FrontendThreadData* TD) {           // IosMaybeSweepCodeBuffers, one target
  IosCodeBufferSweepGate = 1;
  if (TD->IosInSim == 0) { TD->IosMigrated = 1; sweeps_moved++; }
  IosCodeBufferSweepGate = 0;
}
int main(int argc, char** argv) {
  FrontendThreadData TD; g_thread.FrontendPtr = &TD;
  if (argc > 1) setenv("MADEIRA_WOW_SYSCALL_SWEEP", "0", 1);
  TD.IosSweepRegistered = IosWowSweepEnabled();
  FEXCore::Core::CpuStateFrame F {};
  F.Pointers.DispatcherLoopTopFillSRA = 0xD15;
  const uint64_t caller = 0x7000100000, disp = caller + 0x1a0;
  F.ReturningStackLocation = disp; F.State.rip = 0x401000;
  Handler H; FEXCore::HLE::SyscallArguments A;
  auto call = [&](uint64_t sp) { return IosWowSyscallC(&H, &F, &A, sp); };
  if (argc > 1) {
    H.Blocking = [&] { sweep(&TD); };
    auto r = call(caller);
    assert(r.NewSP == 0 && sweeps_moved == 0 && TD.IosInSim == 1);
    std::puts("off"); return 0;
  }
  // (a) blocked + moved: resume at the dispatcher, frame repaired
  H.Blocking = [&] { assert(TD.IosInSim == 0); sweep(&TD); };
  F.InSyscallInfo = 0x8000;
  auto r = call(caller);
  assert(r.NewSP == disp && r.Target == 0xD15 && F.InSyscallInfo == 0 && F.ReturningStackLocation == disp);
  assert(TD.IosInSim == 1 && TD.IosMigrated == 0 && TD.IosSyscallDepth == 0 && !TD.IosSyscallArmed);
  // (b) blocked, not moved: normal return
  H.Blocking = [&] { assert(TD.IosInSim == 0); };
  r = call(caller); assert(r.NewSP == 0 && TD.IosInSim == 1);
  // (c) a callback re-enters simulation (unpark), makes a nested syscall (never parked),
  //     returns; a move before the callback still redirects the outer syscall
  H.Blocking = [&] {
    sweep(&TD);                                   // moved while blocked
    IosWowUnpark(&TD);                            // BTCpuSimulateImpl entry
    Handler inner; inner.Blocking = [&] { assert(TD.IosInSim == 1); sweep(&TD); };
    F.ReturningStackLocation = caller - 0x3000;   // nested dispatcher entry
    auto n = IosWowSyscallC(&inner, &F, &A, caller - 0x3200);
    assert(n.NewSP == 0);                         // nested: never armed, never moved
  };
  r = call(caller); assert(r.NewSP == disp && F.ReturningStackLocation == disp);
  // (d) a stale (deeper) dispatcher SP left by a long-jumped callback: not armed
  F.ReturningStackLocation = caller - 0x3000;
  H.Blocking = [&] { assert(TD.IosInSim == 1); sweep(&TD); };
  r = call(caller); assert(r.NewSP == 0);
  F.ReturningStackLocation = disp;
  // (e) a nested call that never returns (long jump) leaves depth behind; the outer restores it
  H.Blocking = [&] { TD.IosSyscallDepth = 7; };
  r = call(caller); assert(TD.IosSyscallDepth == 0);
  H.Blocking = [&] { sweep(&TD); };
  r = call(caller); assert(r.NewSP == disp);
  std::printf("on moved=%d\n", sweeps_moved);
  return 0;
}
"""
if frame_only:
    # Use the real ABI for the synthetic caller and mock callee. Do not change
    # the extracted production resume/parking logic.
    code = code.replace("virtual uint64_t HandleSyscall(FEXCore::Core::CpuStateFrame*, SyscallArguments*)",
                        "virtual void HandleSyscall(FEXCore::Core::CpuStateFrame*)")
    code = code.replace("uint64_t HandleSyscall(FEXCore::Core::CpuStateFrame* F, FEXCore::HLE::SyscallArguments*)",
                        "void HandleSyscall(FEXCore::Core::CpuStateFrame* F)")
    code = code.replace("IosWowUnpark(TD);\n    return 0;", "IosWowUnpark(TD);")
    code = code.replace("FEXCore::HLE::SyscallArguments A;", "").replace(", &F, &A, ", ", &F, ")
with tempfile.TemporaryDirectory() as tmp:
    c = Path(tmp)/"check.cpp"; exe = Path(tmp)/"check"; c.write_text(code)
    subprocess.run(["c++", "-std=c++20", "-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                    "-no-pie", str(c), "-o", str(exe)], check=True)
    on = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
    assert "on moved=3" in on.stdout, on.stdout + on.stderr
    off = subprocess.run([str(exe), "rollback"], check=True, capture_output=True, text=True)
    assert "off" in off.stdout
    print("PASS: parked blocked syscalls resume at the dispatcher only when moved; nested, stale-stack and long-jump cases stay pinned; rollback never parks")
