#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Host check for DXMT's Direct3D 9 draw-batch guards and opt-in env.MADEIRA_D3D9_FORCE_MT (Grim Dawn WBK361 + Witcher 2).

Reads the committed sources in the dxmt submodule: the device guards a null pod_snapshot and out-of-range SetRef / Draw /
Blit indices, and MADEIRA_D3D9_FORCE_MT=1 keeps D3DCREATE_MULTITHREADED in the device and the native glue. Also checks
that CI runs this check, the config catalog documents the variable and the list policy accepts it.
"""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1200]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (root / "build/obj/build-definition.txt").read_text()
cat = (root / "build/tools/gen-config-catalog.py").read_text()
pol = (root / "app/Madeira/GameRecommendationsList.swift").read_text()

check("CI runs check-dxmt-d9-batch-safety.py",
      "python3 tests/host/check-dxmt-d9-batch-safety.py" in wf)
check("catalog documents env.MADEIRA_D3D9_FORCE_MT (default 0)",
      '"env.MADEIRA_D3D9_FORCE_MT"' in cat and '"default": "0"' in cat[cat.index('"env.MADEIRA_D3D9_FORCE_MT"'):][:160])
check("list policy accepts MADEIRA_D3D9_FORCE_MT = 0 or 1",
      '"MADEIRA_D3D9_FORCE_MT"' in pol and 'case "MADEIRA_D3D9_FORCE_MT":' in pol)

dxmt = root / "dxmt/src"
dev = (dxmt / "d3d9/d3d9_device.cpp").read_text()
glue = (dxmt / "d3d9/unix/d3d9_native_glue.cpp").read_text()
check("device guards pod_snapshot + SetRef/Draw/Blit bounds + opt-in MADEIRA_D3D9_FORCE_MT",
      "!bd.pod_snapshot" in dev
      and "ref.index >= ref_ops.size()" in dev
      and "ref.index >= draws.size()" in dev
      and "ref.index >= blits.size()" in dev
      and 'env::getEnvVar("MADEIRA_D3D9_FORCE_MT") == "1"' in dev)
check("native glue respects opt-in MADEIRA_D3D9_FORCE_MT in CreateDevice and CreateDeviceEx",
      glue.count("d3d9_native_force_mt()") == 2
      and 'std::getenv("MADEIRA_D3D9_FORCE_MT")' in glue)

print("PASS: dxmt-d9-batch-safety" if ok else "FAILED: dxmt-d9-batch-safety")
sys.exit(0 if ok else 1)
