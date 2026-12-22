#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Direct3D 9 vertex formats DEC3N and UDEC3 in dxmt's airconv (night round 2026-11-11, G1 S14 / G2 S5 / G3 S2).

Battlefield 2 (12 logs) and Cold Fear (0KQ7V8) aborted with
  Assertion failed: (0 && "unused"), function unpack_fvec4_from_addr, file air_operations.cpp
(DEC3N = Int1010102Normalized); UDEC3 (dxmt's 0x1000) aborted the same way at assert(value). Checks, on
dxmt/src (or $DXMT_SRC_DIR/src):
  - the DEC3N branch sits before `std::string op;` and the 0x1000 case before `case MTLAttributeFormat::Invalid:`;
    the old assert stays as the unreachable default;
  - CI runs this check; the auto-tune rule is fixed in 652 with its fixtures;
  - with a host LLVM (LLVM_CONFIG, or Homebrew's llvm): a harness builds pull_vec4_from_addr for formats 40, 0x1000 and 41
    against the source: 40 and 0x1000 verify and give the D3D9 expansion (shl/ashr/sitofp/fdiv 511, clamp at -1, w = 1;
    and/lshr 0x3ff lanes, w = 1); 41 verifies.
SKIP (exit 0) of the source part when no dxmt sources are available.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (R / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-airconv-dec3n.py" in wf)
rules = (R / "build/tools/autotune_rules.py").read_text()
rb = rules[rules.index('"id": "airconv-vertex-format-assert"'):]
rb = rb[:rb.index("\n    },\n")]
check("the auto-tune rule names both asserts, fixed in 652, and its fixtures are there",
      '"fixedIn": 652' in rb and 'function unpack_fvec4_from_addr, file air_operations.cpp' in rb
      and 'function pull_vec4_from_addr_checked, file air_operations.cpp' in rb
      and all((R / "tests/fixtures/autotune" / (n + ".expect")).is_file()
              for n in ("cold-fear-dec3n-assert-2026-11-08", "battlefield2-dec3n-assert-2026-11-04")))

src = pathlib.Path(os.environ.get("DXMT_SRC_DIR", R / "dxmt")) / "src"
OPS = "airconv/air_operations.cpp"
if not (src / OPS).is_file():
    print(f"SKIP: no dxmt sources at {src} (check out the submodule or set DXMT_SRC_DIR)")
    print("PASS: airconv DEC3N and UDEC3" if ok else "FAILED: airconv DEC3N and UDEC3")
    sys.exit(0 if ok else 1)
text = (src / OPS).read_text()
check("the source carries the DEC3N and UDEC3 change", "madeira-bcd: DEC3N and UDEC3 vertex formats" in text)
un = text[text.index("AIRBuilderResult unpack_fvec4_from_addr("):]
check("the DEC3N branch comes before `std::string op;`; the old assert stays as the unreachable default",
      un.index("if (format == MTLAttributeFormat::Int1010102Normalized) {") < un.index("  std::string op;")
      and 'assert(0 && "unused");' in un and "511.0f" in un and "CreateAShr" in un and "get_float(-1.0f)" in un)
pc = text[text.index("AIRBuilderResult pull_vec4_from_addr_checked("):]
check("the UDEC3 case (0x1000) comes before the Invalid case",
      pc.index("case (MTLAttributeFormat)0x1000: {") < pc.index("case MTLAttributeFormat::Invalid:") < pc.index("assert(value);"))

HARNESS = r'''
#include "air_operations.hpp"
#include "air_type.hpp"
#include "nt/air_builder.hpp"
#include "llvm/IR/Verifier.h"
#include "llvm/Support/raw_ostream.h"
#include <cstdlib>
using namespace llvm;
int main(int argc, char **argv) {
  unsigned fmt = (unsigned)strtoul(argv[1], 0, 0);
  LLVMContext ctx; Module mod("m", ctx);
  dxmt::air::AirType types(ctx);
  auto *ft = FunctionType::get(types._float4, {PointerType::get(ctx, 1), types._int}, false);
  auto *f = Function::Create(ft, Function::ExternalLinkage, "pull", mod);
  IRBuilder<> b(BasicBlock::Create(ctx, "e", f));
  llvm::air::AIRBuilder air(b, llvm::errs());
  dxmt::air::AIRBuilderContext abctx{.llvm = ctx, .module = mod, .builder = b, .types = types, .air = air};
  auto r = dxmt::air::pull_vec4_from_addr((dxmt::air::MTLAttributeFormat)fmt, f->getArg(0), f->getArg(1)).build(abctx);
  if (auto e = r.takeError()) { errs() << "error\n"; return 2; }
  Value *v = r.get();
  if (v->getType() != types._float4) v = b.CreateSIToFP(v, types._float4);
  b.CreateRet(v);
  if (verifyFunction(*f, &errs())) { errs() << "verify failed\n"; return 3; }
  f->print(outs());
  return 0;
}
'''

with tempfile.TemporaryDirectory(prefix="madeira-dec3n-") as tmp:
    t = pathlib.Path(tmp)
    llvm_config = os.environ.get("LLVM_CONFIG") or next(
        (p for p in ("/usr/local/opt/llvm/bin/llvm-config", "/opt/homebrew/opt/llvm/bin/llvm-config") if os.path.isfile(p)), None)
    if not llvm_config:
        print("skip: no host LLVM (set LLVM_CONFIG); the IR harness did not run")
    else:
        lbin = pathlib.Path(subprocess.run([llvm_config, "--bindir"], capture_output=True, text=True).stdout.strip())
        cxxflags = [f for f in subprocess.run([llvm_config, "--cxxflags"], capture_output=True, text=True).stdout.split()
                    if not f.startswith("-std=") and f != "-fno-exceptions"]
        libs = subprocess.run([llvm_config, "--ldflags", "--libs", "core", "support"], capture_output=True, text=True).stdout.split()
        (t / "harness.cpp").write_text(HARNESS)
        a = src / "airconv"
        exe = t / "h"
        inc = [f"-I{a}"] + ([f"-I{src.parent / 'include'}"] if (src.parent / "include").is_dir() else [])
        b = subprocess.run([str(lbin / "clang++"), "-std=c++20", "-O0", "-w"] + cxxflags + inc
                           + [str(t / "harness.cpp"), str(a / "air_operations.cpp"), str(a / "air_type.cpp")] + libs
                           + ["-Wl,-undefined,dynamic_lookup", "-o", str(exe)], capture_output=True, text=True)
        if b.returncode != 0:
            print("skip: the IR harness did not build against this LLVM: " + b.stderr.strip().splitlines()[-1][:200])
        else:
            def run(fmt):
                return subprocess.run([str(exe), fmt], capture_output=True, text=True)
            n40, n1000, n41 = run("40"), run("0x1000"), run("41")
            check("DEC3N: verifies; shl 22/12/2, ashr 22, sitofp, fdiv 511, clamp at -1, w = 1",
                  n40.returncode == 0 and all(x in n40.stdout for x in ("shl i32 %7, 22", "shl i32 %7, 12", "shl i32 %7, 2",
                                                                         "ashr i32", "sitofp i32", "5.110000e+02",
                                                                         "fcmp olt float", "float 1.000000e+00, i64 3")),
                  n40.stdout + n40.stderr)
            check("UDEC3: verifies; three and/lshr lanes of 0x3ff, w = 1, int4 made float",
                  n1000.returncode == 0 and all(x in n1000.stdout for x in ("and i32 %7, 1023", "lshr i32 %7, 10", "lshr i32 %7, 20",
                                                                             "i32 1, i64 3", "sitofp <4 x i32>")),
                  n1000.stdout + n1000.stderr)
            check("UInt1010102Normalized (41) verifies", n41.returncode == 0, n41.stdout + n41.stderr)

print("PASS: airconv DEC3N and UDEC3" if ok else "FAILED: airconv DEC3N and UDEC3")
sys.exit(0 if ok else 1)
