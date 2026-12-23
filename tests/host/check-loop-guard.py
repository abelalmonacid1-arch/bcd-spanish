#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""dxil-loop-guard (build 648; madeira-d3d12/src/unix/madeira_ags.cpp, madeira_ir_unix.mm, pe/madeira_d3d12.c).

The Last of Us Part I hangs the GPU every time a new game loads (the owner's starts of 2026-11-09 11:25, 13:15 and 13:39):
"[FAULTED] ... CS_ComputeVolProbeBufferWriteCache", a k-d tree walk over light probes with a stack, then the queued command
buffers are discarded and the game stops on its own ray-cast check. A sound tree ends in at most 65536 steps (16-bit node
indices); a tree whose data reads wrong never does. dxil-loop-guard = <hash>[,<hash>...] (the FNV-1a 64 bytecode hashes [dxil-dump]
prints) caps every loop of those shaders whose back edges are conditional exits at 65536 iterations.
"""
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:1500])


fx = root / "tests/fixtures/dxil"

llvm = Path(os.environ.get("LLVM_HOST_BUILD", Path.home() / "madeira-bcd/toolchains/llvm-host-build"))
llvm_src = llvm.parent / "llvm-project/llvm/include"
libs = ["BitWriter", "Analysis", "ProfileData", "DebugInfoDWARF", "Object", "MCParser", "MC", "TextAPI", "DebugInfoCodeView",
        "BitReader", "Core", "Remarks", "BitstreamReader", "BinaryFormat", "Support", "Demangle"]
cxx = shutil.which("clang++")
if not (cxx and llvm_src.is_dir() and all((llvm / "lib" / ("libLLVM%s.a" % l)).is_file() for l in libs)):
    print("skip the host run: no LLVM 15 host build with its bitcode writer (set LLVM_HOST_BUILD; ninja LLVMBitWriter there)")
    sys.exit(0)
else:
    off = root / "madeira-d3d12/tests/offline/atomic64"
    extra = ["-L/usr/local/lib", "-L/opt/homebrew/lib", "-lzstd", "-lz", "-lcurses"] if sys.platform == "darwin" else ["-lzstd", "-lz", "-ltinfo"]
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        common = ["-std=c++17", "-O1", "-fno-rtti", "-I", str(llvm_src), "-I", str(llvm / "include")]
        arch = [str(llvm / "lib" / ("libLLVM%s.a" % l)) for l in libs]
        b1 = subprocess.run([cxx] + common + [str(root / "madeira-d3d12/src/unix/madeira_ags.cpp"), str(off / "lg_main.cpp")] + arch + extra
                            + ["-o", str(t / "lg")], capture_output=True, text=True)
        b2 = subprocess.run([cxx] + common + [str(off / "bcdis.cpp")] + arch + extra + ["-o", str(t / "bcdis")], capture_output=True, text=True)
        check("the pass and the IR printer build against the host LLVM 15", b1.returncode == 0 and b2.returncode == 0, b1.stderr[-800:] + b2.stderr[-800:])
        if b1.returncode == 0 and b2.returncode == 0:
            r = subprocess.run([str(t / "lg"), str(fx / "loop_guard_cs.dxil"), str(t / "out.dxil")], capture_output=True, text=True)
            check("BCD's k-d tree shader gets its three loops capped",
                  r.returncode == 0 and "rc=1 note='3 loop(s) capped at 65536 iterations, 0 left as they were'" in r.stdout, r.stdout + r.stderr)
            if (t / "out.dxil").is_file():
                d = (t / "out.dxil").read_bytes()
                n = struct.unpack_from("<I", d, 28)[0]
                parts = {}
                for i in range(n):
                    o = struct.unpack_from("<I", d, 32 + 4 * i)[0]
                    parts[d[o:o + 4]] = d[o + 8:o + 8 + struct.unpack_from("<I", d, o + 4)[0]]
                p = parts[b"DXIL"]
                bo, bs = struct.unpack_from("<II", p, 16)
                (t / "m.bc").write_bytes(p[8 + bo:8 + bo + bs])
                ir = subprocess.run([str(t / "bcdis"), str(t / "m.bc")], capture_output=True, text=True).stdout
                check("...three counter phis that start at 0, each latch compares next with 65536",
                      len(re.findall(r"%bcd\.lg\d* = phi i32 \[ %bcd\.lg\.next\d*, %\d+ \], \[ 0, %\d+ \]", ir)) == 3
                      and len(re.findall(r"icmp ult i32 %bcd\.lg\.next\d*, 65536", ir)) == 3, ir[:1500])
                check("...the container keeps its parts but the hash and the old bitcode's debug copies",
                      b"HASH" not in parts and b"ILDB" not in parts and b"PSV0" in parts and b"SFI0" in parts, list(parts))
            r = subprocess.run([str(t / "lg"), str(fx / "oit_append_a64.dxil"), str(t / "x.dxil")], capture_output=True, text=True)
            check("a shader without loops is left alone", r.returncode == 0 and r.stdout.startswith("rc=0 "), r.stdout + r.stderr)

print("PASS: dxil-loop-guard" if ok else "FAILED: dxil-loop-guard")
sys.exit(0 if ok else 1)
