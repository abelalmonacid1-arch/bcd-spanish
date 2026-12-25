#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""BCD Host (bcd-host/, build/bcd-host/build.sh): the helper that starts a store game signed in, inside Wine.

  check-bcd-host.py [--require-mingw]
"""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("--require-mingw", action="store_true")
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)) if detail and not cond else ""))
    if not cond:
        failures += 1


HOST = R / "bcd-host"

# ---- the host tests ------------------------------------------------------------------------
cc = shutil.which(os.environ.get("CC_HOST", "cc"))
if not cc:
    check(False, "a C compiler is available for the host tests")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-host-check-") as tmp:
        exe = Path(tmp) / "check"
        flags = [cc, "-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-I", str(HOST / "src")]
        sanitize = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        srcs = [str(HOST / "tests/check.c"), str(HOST / "src/request.c"), str(HOST / "src/report.c"), str(HOST / "src/names.c"), "-o", str(exe)]
        built = subprocess.run(flags + sanitize + srcs, capture_output=True, text=True)
        if built.returncode != 0:
            built = subprocess.run(flags + srcs, capture_output=True, text=True)
        check(built.returncode == 0, "the host tests compile (request.c and report.c, -Wall -Wextra -Werror)", built.stderr[-3000:])
        if built.returncode == 0:
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            last = run.stdout.strip().splitlines()[-1] if run.stdout.strip() else ""
            fails = [l for l in run.stdout.splitlines() if l.startswith("FAIL")]
            check(run.returncode == 0 and re.fullmatch(r"bcd-host checks: all \d+ passed", last), "the host tests pass: " + last, "\n".join(fails[:10]) + run.stderr[-2000:])

# ---- the Windows build ---------------------------------------------------------------------
def toolchain():
    candidates = []
    if os.environ.get("LLVM_MINGW"):
        candidates.append(Path(os.environ["LLVM_MINGW"]))
    candidates.append(R / "toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin")
    candidates.append(Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin")
    return next((c for c in candidates if (c / "x86_64-w64-mingw32-clang").exists()), None)


def imports(data):
    """The DLL names a PE image imports (a small reader: the import directory only)."""
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    opt_size = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    rva = struct.unpack_from("<I", data, opt + 112 + 8)[0]
    sections = [struct.unpack_from("<8sIIII", data, opt + opt_size + 40 * i) for i in range(nsec)]

    def off(r):
        for _, vsize, vaddr, rawsize, rawptr in sections:
            if vaddr <= r < vaddr + max(vsize, rawsize):
                return r - vaddr + rawptr
        raise ValueError("rva outside the sections")
    names = []
    p = off(rva)
    while True:
        name_rva = struct.unpack_from("<I", data, p + 12)[0]
        if not name_rva:
            break
        q = off(name_rva)
        names.append(data[q:data.index(b"\0", q)].decode())
        p += 20
    return names


tc = toolchain()
if not tc:
    check(not args.require_mingw, "llvm-mingw is available for the Windows build (set LLVM_MINGW; --require-mingw makes this a failure)")
else:
    env = dict(os.environ, LLVM_MINGW=str(tc))
    built = subprocess.run(["bash", str(R / "build/bcd-host/build.sh"), "--no-install"], capture_output=True, text=True, env=env)
    check(built.returncode == 0, "build/bcd-host/build.sh builds bcdhost.exe (-Wall -Wextra -Werror, freestanding)", (built.stdout + built.stderr)[-3000:])
    exe = HOST / "out/bcdhost.exe"
    if built.returncode == 0 and exe.exists():
        data = exe.read_bytes()
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        machine = struct.unpack_from("<H", data, pe + 4)[0]
        characteristics = struct.unpack_from("<H", data, pe + 22)[0]
        opt = pe + 24
        subsystem = struct.unpack_from("<H", data, opt + 68)[0]
        dll = struct.unpack_from("<H", data, opt + 70)[0]
        check(machine == 0x8664 and subsystem == 2, "bcdhost.exe is an x86-64 GUI program (no console)")
        check(dll & 0x40 and not (characteristics & 0x1), "...relocatable (dynamic base, relocations not stripped)")
        check([n.lower() for n in imports(data)] == ["kernel32.dll"], "...importing kernel32.dll only (no C runtime)", imports(data))
        check(len(data) < 40_000, f"...small ({len(data)} bytes)")
        image_size = struct.unpack_from("<I", data, opt + 56)[0]
        check(image_size <= 160 * 1024, f"...an image of {image_size // 1024} KB (what its JIT-pool copy takes)")
        check(b"BCD_HOST_REQUEST" not in data and "BCD_HOST_REQUEST".encode("utf-16-le") in data, "...reads BCD_HOST_REQUEST (as UTF-16)")

    installed = R / "app/Madeira/arm64ec-windows"
    if (installed / "bcdhost.exe").exists():
        check((installed / "EpicGamesLauncher.exe").exists()
              and (installed / "EpicGamesLauncher.exe").read_bytes() == (installed / "bcdhost.exe").read_bytes(),
              "the app's EpicGamesLauncher.exe is BCD Host")

print(f"check-bcd-host: {failures} FAILED" if failures else "check-bcd-host: all passed")
sys.exit(1 if failures else 0)
