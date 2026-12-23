#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The kk-retry shim in front of KosmicKrisp (round 668; bcd-games pull request #57 by RageMC; build/mesa-ios/kk-retry).

Under memory pressure iOS ends the Metal compiler service; Metal 4's MTL4Compiler then fails with XPC_ERROR_CONNECTION_INTERRUPTED, KosmicKrisp
hands "Failed to create MTLLibrary" to the game and Enshrouded ends itself. The shim is a small library in front of the real one
(libvulkan_kosmickrisp_real.dylib, re-exported whole): it retries such a compile with a fresh compiler, runs at most four at once, compiles
libraries at the size optimisation level and raises the shader cache cap. Only a game with vulkan = kosmickrisp loads it.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
K = R / "build/mesa-ios/kk-retry"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + ("" if cond or not detail else "\n     " + str(detail)[:1500]))
    ok = ok and bool(cond)


if sys.platform == "darwin" and shutil.which("xcrun") and subprocess.run(["xcrun", "-sdk", "iphoneos", "--show-sdk-path"], capture_output=True).returncode == 0:
    with tempfile.TemporaryDirectory(prefix="bcd-kkr-") as t:
        t = Path(t)
        (t / "app/Madeira/gl").mkdir(parents=True)
        (t / "build/mesa-ios").mkdir(parents=True)
        shutil.copytree(K, t / "build/mesa-ios/kk-retry")
        gl = t / "app/Madeira/gl"

        def stand_in(tag):
            src = t / "kk.c"
            src.write_text('const char *bcd_tag = "%s";\nvoid *vkGetInstanceProcAddr(void *i, const char *n) { return 0; }\n'
                           'void *vkGetDeviceProcAddr(void *d, const char *n) { return 0; }\n' % tag)
            r = subprocess.run(["xcrun", "-sdk", "iphoneos", "clang", "-arch", "arm64", "-mios-version-min=26.0", "-dynamiclib", str(src),
                                "-install_name", "@rpath/libvulkan_kosmickrisp.dylib", "-o", str(gl / "libvulkan_kosmickrisp.dylib")],
                               capture_output=True, text=True)
            return r.returncode == 0, r.stderr

        def run():
            return subprocess.run(["bash", str(t / "build/mesa-ios/kk-retry/build.sh")], capture_output=True, text=True)

        built, err = stand_in("first")
        check("a stand-in KosmicKrisp builds (arm64, iOS 26)", built, err)
        if built:
            r = run()
            lib, real = gl / "libvulkan_kosmickrisp.dylib", gl / "libvulkan_kosmickrisp_real.dylib"
            check("build.sh puts the shim in front of it", r.returncode == 0 and real.is_file()
                  and b"kk-retry: shim in front of KosmicKrisp" in lib.read_bytes() and b"first" in real.read_bytes(), r.stdout + r.stderr)
            cmds = subprocess.run(["xcrun", "otool", "-l", str(lib)], capture_output=True, text=True).stdout
            idreal = subprocess.run(["xcrun", "otool", "-l", str(real)], capture_output=True, text=True).stdout
            check("the shim re-exports @rpath/libvulkan_kosmickrisp_real.dylib, finds it with @loader_path and keeps the library's own name",
                  "LC_REEXPORT_DYLIB" in cmds and "name @rpath/libvulkan_kosmickrisp_real.dylib" in cmds and "path @loader_path" in cmds
                  and "name @rpath/libvulkan_kosmickrisp.dylib" in cmds and "name @rpath/libvulkan_kosmickrisp_real.dylib" in idreal)
            ver = subprocess.run(["xcrun", "vtool", "-show-build", str(lib)], capture_output=True, text=True).stdout.split()
            check("the shim is for iOS 26.0, like the library", "minos" in ver and ver[ver.index("minos") + 1] == "26.0")
            before = real.read_bytes()
            r = run()
            check("a second run (a kept tree) remakes only the shim over the same real library", r.returncode == 0 and real.read_bytes() == before
                  and b"kk-retry: shim in front of KosmicKrisp" in lib.read_bytes(), r.stdout + r.stderr)
            built, err = stand_in("second")
            r = run()
            check("a freshly built KosmicKrisp replaces the older _real", built and r.returncode == 0 and b"second" in real.read_bytes()
                  and b"first" not in real.read_bytes(), r.stdout + r.stderr)
            lib.unlink()
            r = run()
            check("a tree without KosmicKrisp is left alone (and a stray _real is removed)", r.returncode == 0 and not lib.exists() and not real.exists(),
                  r.stdout + r.stderr)
else:
    print("skip the build runs need macOS with Xcode's iOS SDK")

print("PASS: kk-retry shim" if ok else "FAILED: kk-retry shim")
sys.exit(0 if ok else 1)
