#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Check Wine's ARM64EC context conversion (dlls/ntdll/unwind.h) on the host: with the AVX mask the upper 16 vectors
survive, without it they are zeroed, short and long XSTATE are rejected (tests/host/rtcs-xstate.c); and the [veh] handler
log line in dlls/ntdll/exception.c. --wine12 points at another Wine 12 source to check as well."""
import argparse
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def check_wine(tmp, src, version):
    assert "[veh] calling handler " in (src / "dlls/ntdll/exception.c").read_text()
    exe = tmp / "xstate"
    subprocess.run(["cc", "-O2", "-fshort-wchar", "-D__WINESRC__", "-DVERSION=" + str(version),
                    "-I" + str(src), "-I" + str(src / "include"),
                    ROOT / "tests/host/rtcs-xstate.c", "-o", exe], check=True)
    subprocess.run([exe], check=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--wine12", type=Path)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        check_wine(tmp, ROOT / "wine", 12)
        if args.wine12:
            check_wine(tmp, args.wine12, 12)
    print("PASS: ARM64EC context XSTATE conversion and the [veh] handler log")


if __name__ == "__main__":
    main()
