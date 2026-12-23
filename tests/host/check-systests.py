#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""BCD's system tests (tests/systests, the Start menu's "BCD Tests"): RAM test 2/4/6/8/12 GB, RAM test (32-bit), JIT pool test, CPU test,
system info, VC++ and .NET check, disk speed, network test, "Run all tests".

One Windows program, bcd-systest-x64.exe in arm64ec-windows (a session's C:\\windows\\system32) and bcd-systest-x86.exe in i386-windows
(C:\\windows\\syswow64), told what to do by its first argument.
"""
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
SYS = R / "tests/systests"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-3000:]) if detail and not cond else ""))
    ok = ok and bool(cond)


def note(text):
    print("note " + text)


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def pe_info(path):
    data = Path(path).read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    assert data[pe:pe + 4] == b"PE\0\0"
    machine = struct.unpack_from("<H", data, pe + 4)[0]
    characteristics = struct.unpack_from("<H", data, pe + 22)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    subsystem = struct.unpack_from("<H", data, opt + 68)[0]
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    secs = opt + struct.unpack_from("<H", data, pe + 20)[0]
    sections = [struct.unpack_from("<8sIIII", data, secs + 40 * i) for i in range(nsec)]

    def rva2off(rva):
        for _, vsize, vaddr, rsize, roff in sections:
            if vaddr <= rva < vaddr + max(vsize, rsize):
                return roff + rva - vaddr
        raise AssertionError("rva not in a section")

    dd = opt + (112 if magic == 0x20B else 96)
    imp = struct.unpack_from("<I", data, dd + 8)[0]
    names = []
    o = rva2off(imp)
    while True:
        f = struct.unpack_from("<IIIII", data, o)
        if f[3] == 0:
            break
        n = rva2off(f[3])
        names.append(data[n:data.index(b"\0", n)].decode().lower())
        o += 20
    stamp = struct.unpack_from("<I", data, pe + 8)[0]
    return {"machine": machine, "magic": magic, "subsystem": subsystem, "laa": bool(characteristics & 0x20), "imports": names, "stamp": stamp}


ALLOWED = {"kernel32.dll", "user32.dll", "gdi32.dll", "advapi32.dll"}

# ---------------------------------------------------------------- 1. core.h on the Mac
tmp = Path(tempfile.mkdtemp(prefix="bcd-systests-"))
try:
    san = []
    probe = sh(["clang", "-fsanitize=address,undefined", "-x", "c", "-", "-o", str(tmp / "probe")], input="int main(void){return 0;}")
    if probe.returncode == 0 and sh([str(tmp / "probe")]).returncode == 0:
        san = ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"]
    else:
        note("clang has no working sanitizers here; core_test runs without them")
    b = sh(["clang", "-std=gnu11", "-Wall", "-Wextra", "-Werror", *san, "-O1", "-g", "-I", str(SYS), str(SYS / "core_test.c"), "-o", str(tmp / "core_test")])
    check("core.h and core_test.c build with -Wall -Wextra -Werror" + (" and ASan/UBSan" if san else ""), b.returncode == 0, b.stderr)
    if b.returncode == 0:
        t = sh([str(tmp / "core_test")], timeout=600)
        last = t.stdout.strip().splitlines()[-1] if t.stdout.strip() else ""
        m = re.match(r"(\d+) checks, 0 failed", last)
        check("core_test: the host text, the CPU levels, the Visual C++ table and the RAM loop against made-up devices all hold",
              t.returncode == 0 and m is not None and int(m.group(1)) > 4000, t.stdout[-2500:] + t.stderr[-1000:])
finally:
    pass

# ---------------------------------------------------------------- 2. the program, built with llvm-mingw
mingw = None
for cand in (os.environ.get("MINGW"), str(R / "toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin"),
             str(Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin")):
    if cand and (Path(cand) / "x86_64-w64-mingw32-clang").exists():
        mingw = Path(cand)
        break
tracked64 = APP / "arm64ec-windows/bcd-systest-x64.exe"
tracked32 = APP / "i386-windows/bcd-systest-x86.exe"
check("the tracked programs exist: x64 in arm64ec-windows, x86 in i386-windows", tracked64.is_file() and tracked32.is_file())
for path, machine, magic, laa in ((tracked64, 0x8664, 0x20B, None), (tracked32, 0x14C, 0x10B, True)):
    if not path.is_file():
        continue
    p = pe_info(path)
    check(path.name + ": the right machine, a GUI program" + (", large-address-aware" if laa else ""),
          p["machine"] == machine and p["magic"] == magic and p["subsystem"] == 2 and (laa is None or p["laa"] == laa), p)
    check(path.name + ": imports Windows' own DLLs and the C runtime only (everything else is loaded at run time)",
          p["imports"] and all(n in ALLOWED or n.startswith("api-ms-win-crt-") for n in p["imports"]), p["imports"])
    check(path.name + ": no build time in the header (a build is the same bytes every time)", p["stamp"] == 0, p["stamp"])

if mingw is None:
    note("no llvm-mingw here (toolchains/ or ~/madeira-bcd/toolchains): the program was not rebuilt and compared with the tracked binaries")
else:
    out64, out32 = tmp / "ship64", tmp / "ship32"
    env = dict(os.environ, MINGW=str(mingw), SHIP_DIR=str(out64), SHIP_DIR32=str(out32))
    b = sh(["bash", str(R / "tools/build-systests.sh")], cwd=R, env=env)
    check("tools/build-systests.sh builds both programs (no warning that one did not build)",
          b.returncode == 0 and "did not build" not in b.stdout and (out64 / "bcd-systest-x64.exe").is_file() and (out32 / "bcd-systest-x86.exe").is_file(),
          b.stdout[-2000:] + b.stderr[-1000:])
    for built, tracked in ((out64 / "bcd-systest-x64.exe", tracked64), (out32 / "bcd-systest-x86.exe", tracked32)):
        if built.is_file() and tracked.is_file():
            check(tracked.name + ": the tracked program is what the source builds to (rebuild with tools/build-systests.sh and commit it)",
                  hashlib.sha256(built.read_bytes()).hexdigest() == hashlib.sha256(tracked.read_bytes()).hexdigest())

shutil.rmtree(tmp, ignore_errors=True)
sys.exit(0 if ok else 1)
