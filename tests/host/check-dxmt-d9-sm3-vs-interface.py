#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""DXMT Direct3D 9: vs_3_0 outputs reach the pixel shader under the names it reads (round 630, agent O1 S3).

Alan Wake (A6232G): 67 pipelines failed with "Fragment input(s) `user(TANGENT0),user(BINORMAL0),user(NORMAL0)` ... not written by
vertex shader" when the SM3 vertex-output walk dropped every usage but Color, Texcoord and Fog.

Checks (DXMT tree: DXMT_SRC, ./dxmt or ~/madeira-bcd/dxmt; the source part is skipped without one), in the committed
src/airconv/dxso_compile.cpp: the six usages are named in the vertex walk exactly as the pixel side names its inputs and stubs; the
walk still emits only declared outputs (no stub for the new names on the vertex side). CI runs this check. Whether a pipeline links is
the device's to show (Alan Wake, first chapter).
"""
from pathlib import Path
import os, sys

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-dxmt-d9-sm3-vs-interface.py" in wf)

cands = [Path(os.environ["DXMT_SRC"]) if os.environ.get("DXMT_SRC") else None, root / "dxmt", Path.home() / "madeira-bcd/dxmt"]
tree = next((c for c in cands if c and (c / "src/airconv/dxso_compile.cpp").exists()), None)
if tree is None:
    print("skip: no DXMT tree here (CI and the Mac run the source part)")
else:
    once = (tree / "src/airconv/dxso_compile.cpp").read_text()
    walk = once[once.index("bool vs3_sem_color[2] = {};"):]
    walk = walk[:walk.index("// Stub the legacy interpolants the shader does not declare")]
    names = {"BlendWeight": "BLENDWEIGHT", "BlendIndices": "BLENDINDICES", "Normal": "NORMAL", "Tangent": "TANGENT",
             "Binormal": "BINORMAL", "Depth": "DEPTH"}
    check("the vertex walk names the six usages",
          all(("case DxsoUsage::%s:\n          base = \"%s\";" % (u, n)) in walk for u, n in names.items()), walk[-1600:])
    stubs = once[once.index("auto define_stub = [&](const std::string &user) {"):once.index("// PS point-sprite [[point_coord]] input.")]
    check("the pixel side reads and stubs the same names (NORMAL0 ... DEPTH0)",
          all(('define_stub("%s0");' % n) in stubs for n in names.values()))
    check("the walk still defines an output only for a declared usage (base set, then DefineOutput with usage_index)",
          "if (!base)\n          continue;" in walk and ".user = std::string(base) + std::to_string(d.dcl.usage_index)," in walk)

print("PASS: vs_3_0 outputs reach the pixel shader under the names it reads" if ok else "FAILED: DXMT D3D9 SM3 vertex interface")
sys.exit(0 if ok else 1)
