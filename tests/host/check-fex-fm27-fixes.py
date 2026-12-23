#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Host check for Issue #112 (Football Manager 27) in the xtajit64 source (build/src/fex-xtajit64,
Source/Windows/ARM64EC/Module.cpp): the #memmove / #memcpy / #memset $exit_thunk anchor, compiled for ARM64EC with
llvm-mingw, emits the exit thunks (#memmove missing $exit_thunk -> ImageBase+0)
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
FEX_CANDIDATES = [
    Path(os.environ["MADEIRA_FEX_SRC"]) if os.environ.get("MADEIRA_FEX_SRC") else None,
    R / "build/src/fex-xtajit64",
]
FEX_SRC = next((p for p in FEX_CANDIDATES if p and (p / "Source/Windows/ARM64EC/Module.cpp").is_file()), None)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"FAIL: {' '.join(map(str, cmd))}\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}")
    return r.stdout


def main():
    if FEX_SRC is None:
        sys.exit("FAIL: Source/Windows/ARM64EC/Module.cpp not found (build/src/fex-xtajit64 not checked out)")

    with tempfile.TemporaryDirectory() as td:
        patched = (FEX_SRC / "Source/Windows/ARM64EC/Module.cpp").read_text()

        # Compile the snippet with the arm64ec llvm-mingw and prove #memmove$exit_thunk exists
        mingw_candidates = [
            R / "toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin",
            Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin",
        ]
        mingw = next((m for m in mingw_candidates if (m / "arm64ec-w64-mingw32-clang++").is_file()), None)
        if mingw is None:
            sys.exit("FAIL: arm64ec-w64-mingw32-clang++ not found (toolchains/llvm-mingw-20260421-ucrt-macos-universal)")
        test_cpp = Path(td) / "anchor_test.cpp"
        test_obj = Path(td) / "anchor_test.obj"
        test_cpp.write_text(
            "#include <cstddef>\n"
            "#include <cstring>\n"
            "#define ARCHITECTURE_arm64ec 1\n"
            "#if defined(ARCHITECTURE_arm64ec) && defined(__clang__)"
            + patched.split("#if defined(ARCHITECTURE_arm64ec) && defined(__clang__)", 1)[1].split("#endif", 1)[0]
            + "#endif\n"
        )
        run([str(mingw / "arm64ec-w64-mingw32-clang++"), "-c", "-O2", str(test_cpp), "-o", str(test_obj)])
        syms = run([str(mingw / "llvm-nm"), str(test_obj)])
        for sym in ("#memmove$exit_thunk", "#memcpy$exit_thunk", "#memset$exit_thunk", "$iexit_thunk$cdecl$i8$i8i8i8"):
            assert sym in syms, f"missing compiled ARM64EC symbol {sym} in:\n{syms}"
        print("PASS: compiled ARM64EC object emits #memmove$exit_thunk -> $iexit_thunk$cdecl$i8$i8i8i8")


if __name__ == "__main__":
    main()
