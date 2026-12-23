#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX (ARM64EC module): no suspend check at the point a guest CALL returns to, opt-in (MADEIRA_FEX_CALLRET_LEAN).

The change is in the ARM64EC module's source, build/src/fex-xtajit64 (tools/src.sh fex-xtajit64); FEX's own entry point code is
the FEX submodule's (bcd/main), which the WOW64 module shares. Needs those sources and a host C++ compiler; no Wine, FEX build or
game.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
FEX = R / "FEX"
JIT = "FEXCore/Source/Interface/Core/JIT/JIT.cpp"
failures = []


def check(what, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + what)
    if not cond:
        failures.append(what)
        if detail:
            print("      " + str(detail)[:1500])
    return cond


if not (FEX / JIT).is_file():
    print(f"SKIP: no FEX sources at {FEX} (check out the submodule)")
    sys.exit(0)
EC = Path(subprocess.run(["bash", str(R / "tools/src.sh"), "fex-xtajit64"], check=True, capture_output=True, text=True).stdout.strip().splitlines()[-1])
fex_jit = (FEX / JIT).read_text()
ec_jit = (EC / JIT).read_text()

with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    # ---- the switch and the entry point code, compiled and run on the host
    cxx = os.environ.get("CXX") or shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")
    if not cxx:
        print("SKIP: no C++ compiler for the behaviour parts")
        sys.exit(0)
    else:
        jit = ec_jit
        helper = jit[jit.index("// callret-lean-test:begin"):jit.index("// callret-lean-test:end")]
        (t / "sw.cpp").write_text("#include <cstdlib>\n#include <cstdio>\n" + helper + "\nint main() { printf(\"%d\\n\", CallRetLeanEnabled() ? 1 : 0); return 0; }\n")
        on_build = subprocess.run([cxx, "-std=c++20", "-DFEX_IOS_HOST=1", "-DARCHITECTURE_arm64ec=1", "-Wall", "-o", str(t / "sw-ec"), str(t / "sw.cpp")], capture_output=True, text=True)
        off_build = subprocess.run([cxx, "-std=c++20", "-Wall", "-o", str(t / "sw-other"), str(t / "sw.cpp")], capture_output=True, text=True)
        if check("the switch compiles on the host, with and without the iOS ARM64EC defines", on_build.returncode == 0 and off_build.returncode == 0, on_build.stderr + off_build.stderr):
            def ask(exe, value):
                env = {k: v for k, v in os.environ.items() if k != "MADEIRA_FEX_CALLRET_LEAN"}
                if value is not None:
                    env["MADEIRA_FEX_CALLRET_LEAN"] = value
                return subprocess.run([str(t / exe)], capture_output=True, text=True, env=env).stdout.strip()
            values = [None, "", "0", "1", "11", "1 ", "on", "true", "2"]
            check('only exactly "1" switches it on (unset, empty, 0, 11, "1 ", on, true, 2 are off)',
                  [ask("sw-ec", v) for v in values] == ["0", "0", "0", "1", "0", "0", "0", "0", "0"])
            check("outside the iOS ARM64EC module the answer is false whatever the variable says", [ask("sw-other", v) for v in values] == ["0"] * len(values))

        def entry_code(text):
            fn = text[text.index("void Arm64JITCore::EmitEntryPoint("):]
            fn = fn[:fn.index("\n}\n") + 3]
            blk = text[text.index("      if (BlockIROp->EntryPoint) {"):text.index("      if (PendingCallReturnTargetLabel) {\n        // If there is still a pending call return target")]
            return fn, blk
        harness = r'''
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstddef>
#include <map>
#include <string>
#include <vector>
namespace ARMEmitter {
enum class Size { i64Bit };
enum class ExtendedType { LSL_64 };
struct Reg { static constexpr int rsp = 31; };
struct XReg { static constexpr int rsp = 31; };
struct BackwardLabel {};
static bool IsImmAddSub(uint64_t v) { return v < 4096; }
}
namespace FEXCore::Core { struct CPUState { uint64_t InlineJITBlockHeader; }; }
struct Lbl { int id; };
static const int TMP1 = 10, STATE = 28;
static const uint64_t MaxSpillSlotSize = 32;
static bool g_lean;
@HELPER@
struct Arm64JITCore {
  std::vector<std::string> ops;
  Lbl* PendingTargetLabel = nullptr;
  Lbl* PendingCallReturnTargetLabel = nullptr;
  std::map<int, Lbl> CallReturnTargets;
  struct { std::map<uint64_t, uint8_t*> EntryPoints; uint8_t* BlockBegin; } CodeData;
  struct DD { std::vector<std::pair<uint64_t, long>> GuestOpcodes; } dd, *DebugData = &dd;
  uint8_t buf[16];
  uint64_t SpillSlots = 0;
  template <class T> T GetCursorAddress() { return (T)(buf + ops.size()); }
  void b_OrRestart(Lbl* l) { ops.push_back("b L" + std::to_string(l->id)); }
  void BindOrRestart(Lbl* l) { ops.push_back("bind L" + std::to_string(l->id)); }
  template <class... A> void adr_OrRestart(A&&...) { ops.push_back("adr header"); }
  template <class... A> void str(A&&...) { ops.push_back("str header"); }
  template <class... A> void sub(A&&... a) { ops.push_back(sizeof...(a) == 4 ? "sub sp, imm" : "sub sp, reg"); }
  template <class... A> void LoadConstant(A&&...) { ops.push_back("mov const"); }
  void EmitTFCheck() { ops.push_back("tf-check"); }
  void EmitSuspendInterruptCheck() { ops.push_back("suspend-check"); }
#if PATCHED
  void EmitEntryPoint(ARMEmitter::BackwardLabel& HeaderLabel, bool CheckTF, bool SkipSuspendCheck = false);
#else
  void EmitEntryPoint(ARMEmitter::BackwardLabel& HeaderLabel, bool CheckTF);
#endif
  void Block(int Node, Lbl* Target, uint64_t Entry, bool CheckTF);
};
@FN@
void Arm64JITCore::Block(int Node, Lbl* Target, uint64_t Entry, bool CheckTF) {
  struct { bool EntryPoint; uint64_t GuestEntryOffset; } blk = { true, 0x40 }, *BlockIROp = &blk;
  ARMEmitter::BackwardLabel JITCodeHeaderLabel;
  CodeData.BlockBegin = buf;
@BLOCK@
}
int main() {
  // every state: who is pending x trap flag test x spill slots
  for (int pending = 0; pending < 4; pending++)
    for (int tf = 0; tf < 2; tf++)
      for (uint64_t slots : {0ull, 2ull, 4096ull}) {
        Arm64JITCore j;
        Lbl target { 1 }, other { 9 };
        j.SpillSlots = slots;
        int node = 7;
        j.CallReturnTargets.try_emplace(8, Lbl { 8 });
        if (pending == 1) j.PendingTargetLabel = &target;                                       // a branch falls into this block
        if (pending == 2) j.PendingCallReturnTargetLabel = &j.CallReturnTargets.try_emplace(node, Lbl { 7 }).first->second;   // the call it is the return block of
        if (pending == 3) j.PendingCallReturnTargetLabel = &j.CallReturnTargets.find(8)->second;   // a call that returns elsewhere
        if (pending != 2) j.CallReturnTargets.try_emplace(node, Lbl { 7 });
        j.Block(node, &target, 0x140000000ull, tf != 0);
        printf("pending=%d tf=%d slots=%llu:", pending, tf, (unsigned long long)slots);
        for (auto& o : j.ops) printf(" %s;", o.c_str());
        printf(" | entry=%d pcr=%s\n", (int)j.CodeData.EntryPoints.size(), j.PendingCallReturnTargetLabel ? "set" : "null");
      }
  return 0;
}
'''
        outs = {}
        ok_build = True
        for name, text, patched in (("fex", fex_jit, 0), ("lean", ec_jit, 1)):
            fn, blk = entry_code(text)
            src = harness.replace("@FN@", fn).replace("@BLOCK@", blk)
            # the harness's switch: the module's own function is replaced by one the test sets (its parsing is checked above)
            src = src.replace("@HELPER@", "static bool CallRetLeanEnabled() { return g_lean; }" if patched else "")
            src = src.replace("int main() {", "int main(int argc, char** argv) {\n  g_lean = argc > 1 && argv[1][0] == '1';", 1)
            (t / f"e-{name}.cpp").write_text(src)
            b = subprocess.run([cxx, "-std=c++20", f"-DPATCHED={patched}", "-Wall", "-Wno-unused-variable", "-Wno-unused-parameter", "-o", str(t / f"e-{name}"), str(t / f"e-{name}.cpp")],
                               capture_output=True, text=True)
            if b.returncode:
                ok_build = False
                print("\n".join(l for l in b.stderr.splitlines() if "error" in l)[:2500])
        if check("FEX's and the module's entry point code compile on the host with a recording emitter", ok_build):
            base = subprocess.run([str(t / "e-fex")], capture_output=True, text=True).stdout.splitlines()
            off = subprocess.run([str(t / "e-lean"), "0"], capture_output=True, text=True).stdout.splitlines()
            on = subprocess.run([str(t / "e-lean"), "1"], capture_output=True, text=True).stdout.splitlines()
            check("24 states are covered, and FEX's own code tests the doorbell in every one of them",
                  len(base) == 24 and all(" suspend-check;" in l for l in base) and len(set(base)) >= 12)
            check("switch off: the module's code emits exactly what FEX's own code emits, in all 24 states", off == base,
                  [x for x in zip(base, off) if x[0] != x[1]][:2])
            lean_lines = [i for i, l in enumerate(base) if l.startswith("pending=2 ")]
            expected = [l.replace(" suspend-check;", "") if i in lean_lines else l for i, l in enumerate(base)]
            check("switch on: only the entry point directly after its own call loses the test (6 states); a branch falling in, a call "
                  "returning elsewhere and a plain entry point keep it, and everything else in the header stays",
                  on == expected and len(lean_lines) == 6 and all(" suspend-check;" in on[i] for i in range(24) if i not in lean_lines),
                  [x for x in zip(expected, on) if x[0] != x[1]][:2])
            check("the header's other parts are still emitted there (the block header's address, the trap flag test, the spill slots)",
                  all("adr header; str header;" in on[i] for i in lean_lines) and any("tf-check;" in on[i] for i in lean_lines)
                  and any("sub sp, imm;" in on[i] for i in lean_lines) and any("mov const; sub sp, reg;" in on[i] for i in lean_lines))

print("FAILED: fex callret lean" if failures else "PASS: fex callret lean")
sys.exit(1 if failures else 0)
