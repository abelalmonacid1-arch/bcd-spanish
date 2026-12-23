#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""D3D9 fixed-function light array cleared before the enabled lights are packed
(dxmt 0ec3585 by alantangok); the DXMT frontend's source, no device.

The generated fixed-function vertex shader evaluates all eight light slots and masks the inactive
ones with a zero attenuation. PackDrawConstants uploaded only the enabled slots into ring memory
that is recycled, so a stale NaN in an unused slot survives multiplication by zero and corrupts a
colour channel (upstream: RAN character select, magenta barrel frames 6 of 19 -> 0 of 19 on an
iPad Air 5). The change clears the whole light array (8 x 112 bytes at ffp_base + 256) first; the
enabled lights are packed the same way after it and the neighbouring uniforms are not touched.
"""
from pathlib import Path
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
src_path = root / "dxmt/src/d3d9/d3d9_device.cpp"
test_path = root / "dxmt/tests/d3d9/check_ffp_light_upload.py"
if not src_path.is_file():
    print("SKIP: no dxmt checkout (run in the full tree)")
    sys.exit(0)
failures = []


def check(what, cond):
    print(("PASS: " if cond else "FAIL: ") + what)
    if not cond:
        failures.append(what)


if not test_path.is_file() or not shutil.which("clang++"):
    print("SKIP: the ASan/UBSan harness needs dxmt/tests/d3d9/check_ffp_light_upload.py and clang++")
else:
    r = subprocess.run([sys.executable, str(test_path), str(src_path)], capture_output=True, text=True)
    print(r.stdout.rstrip())
    check("upstream's host check passes on the current source", r.returncode == 0)

print("FAILED: D3D9 fixed-function light upload" if failures else "PASS: D3D9 fixed-function light upload")
sys.exit(1 if failures else 0)
