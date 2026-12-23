#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The aarch64 wow64.dll answers a NULL SID instead of reading through it (round 624, Garry's Mod).

  - in the shipped aarch64-windows/wow64.dll, the compiled wow64_NtQueryInformationToken guards the SID with cbz before reading SubAuthorityCount.
"""
import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
dll = root / "app/Madeira/aarch64-windows/wow64.dll"
ok = True


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:1500])


objdump = shutil.which("llvm-objdump") or (shutil.which("xcrun") and "xcrun")
if objdump:
    cmd = ["xcrun", "llvm-objdump"] if objdump == "xcrun" else [objdump]
    out = subprocess.run(cmd + ["-d", "--disassemble-symbols=wow64_NtQueryInformationToken", str(dll)],
                         capture_output=True, text=True).stdout
    lines = [l.split("\t", 1)[1].strip() for l in out.splitlines() if "\t" in l and l.strip()[:1].isalnum()]
    guarded = any(
        lines[i].startswith("cbz\t") and i + 1 < len(lines) and "ldrb\t" in lines[i + 1] and "#0x1]" in lines[i + 1]
        for i in range(len(lines) - 1)
    )
    check("compiled wow64_NtQueryInformationToken guards sid with cbz before reading SubAuthorityCount", guarded, "\n".join(lines[:40]))
else:
    check("llvm-objdump is there to disassemble wow64.dll", False)
print("PASS: wow64 token null sid" if ok else "FAILED: wow64 token null sid")
sys.exit(0 if ok else 1)
