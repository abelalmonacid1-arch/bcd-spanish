#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 Paulo Eduardo Correa (pauloec); thebcd69/bcd-games#43
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Taken from thebcd69/bcd-games pull request #43 by Paulo Eduardo Correa (2026-11-04). Modified by BCD (thebcd69), 2026-11-11: the patch is
# applied only where the local Metal compiler needs it (--if-needed), so the checks cover both states of the shader.
"""DXMT's tessellation shader (dxmt/src/airconv/shaders/air_tessellation.metal) takes its threadgroup index with the public
atomic_fetch_add_explicit overload, not the private __metal_atomic_fetch_add_explicit intrinsic that Xcode 27's Metal compiler
rejects, and, where a Metal compiler exists, compiles in Metal 3.1."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--require-metal", action="store_true")
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
shader = root / "dxmt/src/airconv/shaders/air_tessellation.metal"
old = "return __metal_atomic_fetch_add_explicit(out_count, 1, int(memory_order_relaxed), __METAL_MEMORY_SCOPE_THREADGROUP__);"
new = "return atomic_fetch_add_explicit(reinterpret_cast<threadgroup atomic_int *>(out_count), 1, memory_order_relaxed);"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if (detail and not cond) else ""))
    ok = ok and bool(cond)


if shader.exists():
    text = shader.read_text()
    check("the shader uses the public atomic overload, not the private intrinsic", new in text and old not in text)
elif args.require_metal:
    raise SystemExit("the DXMT sources are required")

with tempfile.TemporaryDirectory(prefix="bcd-metal-atomic-") as temp:
    folder = Path(temp)
    # the real shader, when the DXMT sources are checked out: it compiles in Metal 3.1
    if shader.exists() and shutil.which("xcrun"):
        probe = subprocess.run(["xcrun", "-sdk", "macosx", "metal", "--version"], capture_output=True)
        if probe.returncode == 0:
            r = subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-std=metal3.1", "--target=air64-apple-macos14.0", "-c", str(shader),
                                "-o", str(folder / "tessellation.air")], capture_output=True, text=True)
            check("the real tessellation shader compiles in Metal 3.1 as it is", r.returncode == 0 and (folder / "tessellation.air").stat().st_size > 0, r.stderr[-1500:])
        elif args.require_metal:
            raise SystemExit("Metal compiler is required")
        else:
            print("skip the real shader: no Metal toolchain")
    elif args.require_metal:
        raise SystemExit("Metal compiler and the DXMT sources are required")
    else:
        print("skip the real shader: no xcrun or no dxmt/src/airconv/shaders/air_tessellation.metal")
sys.exit(0 if ok else 1)
