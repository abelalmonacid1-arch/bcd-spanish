#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""DXMT's winemetal and Metal's private shader-cache calls.

Metal's private shader-cache path calls (MTLSetShaderCachePath / MTLGetShaderCachePath, cache.c) are
weak imports, so a system without them still starts the app (metal.md section 1.3); a missing one
reports "no cache path" as DXMT_NO_PRIVATE_API does (its callers then keep the system default).
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
dxmt = root / "dxmt"
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


if not (dxmt / "src/winemetal/unix/cache.c").is_file():
    print(f"SKIP: no dxmt sources at {dxmt} (check out the submodule)")
    sys.exit(0)

with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    sdk = shutil.which("xcrun") and subprocess.run(["xcrun", "--sdk", "iphoneos", "--show-sdk-path"],
                                                   capture_output=True, text=True).stdout.strip()
    if not sdk:
        print("SKIP: no iOS SDK for the import check (macOS CI runs it)")
    else:
        def imports(name):
            o = t / f"{name}.o"
            b = subprocess.run(["xcrun", "-sdk", "iphoneos", "clang", "-target", "arm64-apple-ios27.0", "-isysroot", sdk,
                                "-fblocks", "-O2", "-x", "objective-c", "-I", str(dxmt / "include"), "-I", str(dxmt / "libs"),
                                "-I", str(dxmt / "src/winemetal"), "-c", str(dxmt / "src/winemetal/unix/cache.c"),
                                "-o", str(o)], capture_output=True, text=True)
            if b.returncode:
                print(b.stderr[-2000:])
                return None
            return subprocess.run(["xcrun", "nm", "-m", str(o)], capture_output=True, text=True).stdout
        after = imports("cache")
        check("cache.c compiles for iOS 27 and imports both calls weak",
              after is not None and "weak external _MTLSetShaderCachePath" in after
              and "weak external _MTLGetShaderCachePath" in after)

print("PASS: winemetal's shader-cache calls" if ok else "FAILED: winemetal's shader-cache calls")
sys.exit(0 if ok else 1)
