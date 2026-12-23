#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The D3D12 runtime's helper kernels on iOS 18 (gameplay.md section 1.2 of the iOS 18 audit).

iOS 18's loader reads AIR 2.7 at most, and a metallib compiled with no target takes the SDK's own
AIR version. This compiles mad_kernels.metal with no target and with --target=air64-apple-ios18.0
and reads both metallibs: the iOS 18 copy must be readable there and hold the same functions.
"""
from pathlib import Path
import shutil, struct, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
metal = root / "madeira-d3d12/src/pe/mad_kernels.metal"
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


def functions(data):
    """(name, (air_major, air_minor, msl_major, msl_minor)) of each function of a metallib."""
    fl = struct.unpack_from("<Q", data, 24)[0]
    count = struct.unpack_from("<I", data, fl)[0]
    p, out = fl + 4, []
    for _ in range(count):
        size = struct.unpack_from("<I", data, p)[0]
        q, end, name, vers = p + 4, p + size, None, None
        while q < end and data[q:q + 4] != b"ENDT":
            ln = struct.unpack_from("<H", data, q + 4)[0]
            if data[q:q + 4] == b"NAME":
                name = data[q + 6:q + 6 + ln].rstrip(b"\0").decode()
            elif data[q:q + 4] == b"VERS":
                vers = struct.unpack_from("<4H", data, q + 6)
            q += 6 + ln
        out.append((name, vers))
        p = end
    return out


have_metal = shutil.which("xcrun") and subprocess.run(["xcrun", "-sdk", "iphoneos", "--find", "metal"],
                                                      capture_output=True).returncode == 0
if not have_metal:
    print("SKIP: no Metal compiler for the AIR check")
else:
    with tempfile.TemporaryDirectory() as t:
        libs = {}
        for name, extra in (("first", []), ("ios18", ["--target=air64-apple-ios18.0"])):
            out = Path(t) / f"{name}.metallib"
            r = subprocess.run(["xcrun", "-sdk", "iphoneos", "metal", "-std=metal3.0"] + extra + ["-o", str(out), str(metal)],
                               capture_output=True, text=True)
            check(f"the {name} copy compiles", r.returncode == 0)
            if r.returncode:
                print(r.stderr[-2000:])
            else:
                libs[name] = out.read_bytes()
        if len(libs) == 2:
            f18, f = functions(libs["ios18"]), functions(libs["first"])
            print("     iOS 18 copy: " + ", ".join(f"{n} AIR {v[0]}.{v[1]} MSL {v[2]}.{v[3]}" for n, v in f18))
            print("     first copy:  " + ", ".join(f"{n} AIR {v[0]}.{v[1]}" for n, v in f))
            check("the iOS 18 copy: every function AIR <= 2.7 and MSL <= 3.2 (what iOS 18's loader reads)",
                  f18 and all(v and (v[0], v[1]) <= (2, 7) and (v[2], v[3]) <= (3, 2) for _, v in f18))
            check("the same functions as the first copy", sorted(n for n, _ in f18) == sorted(n for n, _ in f))
            hdr = subprocess.run(["xcrun", "-sdk", "iphoneos", "metal-readobj", "--file-header", str(Path(t) / "ios18.metallib")],
                                 capture_output=True, text=True).stdout
            check("its header names iOS 18.0", "PlatformMajor: 18" in hdr and "PlatformMinor: 0" in hdr
                  and "METALLIB_PLATFORM_IOS" in hdr)

print("PASS: D3D12 helper kernels for iOS 18" if ok else "FAILED: D3D12 helper kernels for iOS 18")
sys.exit(0 if ok else 1)
