#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""D3DXCreateVolumeTextureFromResourceExA/W (GTA IV, build 574) in the Wine submodule.

Checks: every wine/dlls/d3dx9_NN/d3dx9_NN.spec exports both functions as stdcall (no stubs), d3dx9_36/texture.c implements both
by loading the RT_RCDATA resource, and it compiles (llvm-mingw, when present); the workflow runs this check; auto-tune names the
stub as fixed in 576.
"""
from pathlib import Path
import subprocess, sys
root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


wine = root / "wine"
if (wine / "dlls/d3dx9_36/texture.c").is_file():
    specs = sorted((wine / "dlls").glob("d3dx9_*/d3dx9_*.spec"))
    check("no d3dx9 spec keeps the stubs, every one exports both",
          specs and all("@ stub D3DXCreateVolumeTextureFromResourceEx" not in s.read_text() and
                        s.read_text().count("@ stdcall D3DXCreateVolumeTextureFromResourceEx") == 2 for s in specs))
    tex = (wine / "dlls/d3dx9_36/texture.c").read_text()
    check("both functions load the RT_RCDATA resource and hand it to the in-memory call",
          tex.count("D3DXCreateVolumeTextureFromFileInMemoryEx(device, buffer, size, width, height, depth") == 2 and
          "FindResourceW(srcmodule, resource, (const WCHAR *)RT_RCDATA)" in tex)
    cc = next(iter(sorted((root / "toolchains").glob("llvm-mingw-*/bin/x86_64-w64-mingw32-clang"))), None)
    inc = wine / "build-arm64ec/include"
    if cc and inc.is_dir():
        b = subprocess.run([str(cc), "-fsyntax-only", "-D__WINESRC__", "-I", str(wine / "include"),
                            "-I", str(wine / "dlls/d3dx9_36"), "-I", str(inc), str(wine / "dlls/d3dx9_36/texture.c")],
                           capture_output=True, text=True)
        check("texture.c compiles", b.returncode == 0)
    else:
        print("SKIP: no llvm-mingw or configured Wine build to compile with")
else:
    print("SKIP: no wine sources (check out the submodule)")
wf = (root / "build/obj/build-definition.txt").read_text()
check("the workflow checks it", "python3 tests/host/check-d3dx9-volume-resource.py" in wf)
rules = (root / "build/tools/autotune_rules.py").read_text()
check("auto-tune names the stub as fixed in 576", '"id": "d3dx9-volume-resource-stub"' in rules and '"fixedIn": 576' in
      rules[rules.index('"id": "d3dx9-volume-resource-stub"'):][:400])
print("PASS: d3dx9 volume resource" if ok else "FAILED: d3dx9 volume resource")
sys.exit(0 if ok else 1)
