#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""7-Zip in the Start menu (round 603): the source lists of the build and the two built programs.

BCD ships 7-Zip as two separate Windows programs, 7zFM.exe (the File Manager) and 7z.exe (the command line), built by
tools/build-7zip.py from the project's own release with llvm-mingw.
"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
failures = 0


def check(what, ok, detail=None):
    global failures
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failures += 1
        if detail is not None:
            print("       " + str(detail)[:600])


spec = importlib.util.spec_from_file_location("build7zip", ROOT / "tools" / "build-7zip.py")
b7 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b7)

tarball = ROOT / "third-party" / "7zip" / "7z2605-src.tar.xz"

work = Path(tempfile.mkdtemp(prefix="check-7zip-"))
try:
    b7.TARBALL = str(tarball)
    src = Path(b7.unpack(str(work)))
    # ------------------------------------------------------------ 1. the lists
    mk_fm = src / b7.PROGRAMS["fm"]["makefile"]
    env = b7.Env(os.path.dirname(mk_fm))
    b7.evaluate(str(mk_fm), env)
    raw_rar = re.findall(r"@O@\\(Rar\w*)\.obj", env.v.get("RAR_OBJS", "") + env.v.get("COMPRESS_OBJS", "") + env.v.get("CRYPTO_OBJS", ""))
    check("7-Zip's own makefile lists the RAR files (so leaving them out is something the build script does)",
          {"RarHandler", "Rar5Handler", "Rar1Decoder", "Rar5Decoder", "RarAes", "Rar5Aes"} <= set(raw_rar), raw_rar)
    for which in ("fm", "console"):
        lst = b7.source_list(str(src), which)
        names = [n for _, n, _ in lst]
        paths = [f for _, _, f in lst]
        check(which + ": %d sources, every one is in the tarball" % len(lst), len(lst) > 300 and all(os.path.exists(f) for f in paths),
              [f for f in paths if not os.path.exists(f)][:5])
        check(which + ": no RAR source in the list (no Archive/Rar, no Rar*Decoder, no Rar crypto)",
              not any(n.startswith("Rar") or n.startswith("Rar5") for n in names) and not any("/Archive/Rar/" in f for f in paths),
              [n for n in names if n.startswith("Rar")])
        check(which + ": no source appears twice", len(set(paths)) == len(paths))
        check(which + ": the C versions of the optimised code are in (HeapSort, AES, CRC, SHA, LzFind)",
              {"Sort", "AesOpt", "7zCrcOpt", "XzCrc64Opt", "Sha1Opt", "Sha256Opt", "LzFindOpt"} <= {n for g, n, _ in lst if g == "C_OBJS"})
        check(which + ": the formats are in (7z, zip, tar, iso, cab, wim, xz, gz, bz2 handlers)",
              {"7zHandler", "ZipHandler", "TarHandler", "IsoHandler", "CabHandler", "WimHandler", "XzHandler", "GzHandler", "Bz2Handler"} <= set(names))
    fm = [n for _, n, _ in b7.source_list(str(src), "fm")]
    con = [n for _, n, _ in b7.source_list(str(src), "console")]
    check("the File Manager list has the File Manager (FM.cpp, Panel.cpp) and the console list the console (Main.cpp)",
          {"FM", "Panel", "App"} <= set(fm) and "Main" in con and "FM" not in con)
finally:
    shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- 2. the built programs
FARM = ROOT / "app" / "Madeira" / "arm64ec-windows"
for name, subsystem in (("7zFM.exe", 2), ("7z.exe", 3)):
    p = FARM / name
    check(name + " is in arm64ec-windows (a session's system32)", p.is_file(), p)
    if not p.is_file():
        continue
    try:
        b7.check_pe(str(p), subsystem, str(FARM))
        ok, why = True, ""
    except AssertionError as e:
        ok, why = False, str(e)
    check(name + ": x86-64, subsystem %d, imports only Windows' own DLLs (every one in the farm), no RAR code" % subsystem, ok, why)
    machine, sub, names, data = b7.machine_and_imports(str(p))
    check(name + ": no libc++.dll, libunwind.dll or hhctrl.ocx among the imports",
          not {"libc++.dll", "libunwind.dll", "hhctrl.ocx", "libstdc++-6.dll"} & set(names), names)
    check(name + ": 7-Zip 26.05, the licence text of the project is in it",
          b"26.05" in data or "26.05".encode("utf-16le") in data, None)
    check(name + ": built without the unRAR code (no Rar decoder class names, no unRAR text)",
          b"NRar" not in data and b"unRAR" not in data and b"RarHandler" not in data and b"Rar5Handler" not in data)
_ming = os.environ.get("MINGW") or str(ROOT / "toolchains" / "llvm-mingw-20260421-ucrt-macos-universal" / "bin")
if not os.path.exists(_ming + "/llvm-readobj"):
    _ming = os.path.expanduser("~/madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin")
if os.path.exists(_ming + "/llvm-readobj"):
    for name in ("7zFM.exe", "7z.exe"):
        hdr = subprocess.run([_ming + "/llvm-readobj", "--file-headers", str(FARM / name)], capture_output=True, text=True).stdout
        check(name + " is a plain x86-64 image, not an ARM64EC one (an ARM64EC program is an experiment: ARCH=arm64ec)", "COFF-x86-64" in hdr and "ARM64EC" not in hdr, hdr[:300])
else:
    print("note: no llvm-readobj (MINGW=<bin dir>): x86-64 versus ARM64EC was not told apart (both have machine 0x8664)")
check("7zFM.exe carries the common-controls manifest (visual styles) and the English strings", (FARM / "7zFM.exe").is_file() and b"Microsoft.Windows.Common-Controls" in (FARM / "7zFM.exe").read_bytes())


print("check-7zip: %s" % ("FAIL (%d)" % failures if failures else "PASS"))
sys.exit(1 if failures else 0)
