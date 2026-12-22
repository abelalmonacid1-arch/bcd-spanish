# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Shared by the checks of winemetal's presentation code (check-framegen-live.py, check-present-fx.py, check-lsfg.py, ...): where
dxmt/src/winemetal/unix/winemetal_unix.c is (dxmt/src, or $DXMT_SRC_DIR/src), its text, cutting pieces out of it, and compiling it
for iOS.
"""
import os
import shutil
import subprocess
from pathlib import Path

R = Path(__file__).resolve().parents[2]
SRC = Path(os.environ.get("DXMT_SRC_DIR", R / "dxmt")) / "src"
REL = "dxmt/src/winemetal/unix/winemetal_unix.c"
FILE = SRC / "winemetal" / "unix" / "winemetal_unix.c"


def have_sources():
    return FILE.is_file()


def source():
    """The text of winemetal_unix.c."""
    return FILE.read_text()


def body(text, start):
    """The function that starts with `start`, up to its closing brace in column 0."""
    a = text.index(start)
    return text[a:text.index("\n}\n", a) + 3]


def cut(text, start, end):
    """The text from `start` (which must be there exactly once) up to and including the first `end` after it."""
    if text.count(start) != 1:
        raise ValueError(f"{start[:80]!r} is in the text {text.count(start)} times, not once")
    a = text.index(start)
    return text[a:text.index(end, a) + len(end)]


def compile_ios(path=None):
    """(ran, ok, stderr): winemetal_unix.c (or `path`) compiled for iOS arm64 with the flags of build/dxmt-ios/build.sh (syntax only)."""
    path = Path(path) if path else FILE
    d = SRC.parent
    if not shutil.which("xcrun") or not (d / "include").is_dir():
        return False, False, ""
    sdk = subprocess.run(["xcrun", "--sdk", "iphoneos", "--show-sdk-path"], capture_output=True, text=True)
    if sdk.returncode or not sdk.stdout.strip():
        return False, False, ""
    c = subprocess.run(["xcrun", "-sdk", "iphoneos", "clang", "-arch", "arm64", "-isysroot", sdk.stdout.strip(),
                        "-miphoneos-version-min=18.0", "-fblocks", "-O2", "-x", "objective-c", "-fsyntax-only",
                        f"-I{d}/include", f"-I{d}/libs", f"-I{SRC}/winemetal", f"-I{SRC}/airconv", str(path)],
                       capture_output=True, text=True)
    return True, c.returncode == 0, c.stderr
