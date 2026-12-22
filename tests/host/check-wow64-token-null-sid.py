#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The aarch64 wow64.dll answers a NULL SID instead of reading through it (round 624, Garry's Mod).

  - wine/dlls/wow64/security.c guards the SID in wow64_NtQueryInformationToken;
  - the shipped aarch64-windows/wow64.dll is a valid ARM64 PE image whose .text ends below the next section;
  - when llvm-objdump is there, the compiled wow64_NtQueryInformationToken guards the SID with cbz before reading SubAuthorityCount.
"""
import shutil
import struct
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


wine_sec = root / "wine/dlls/wow64/security.c"
sec_src = wine_sec.read_text(errors="replace") if wine_sec.is_file() else ""
check("wine/dlls/wow64/security.c carries the NULL-SID change", "madeira-bcd: NULL SID" in sec_src)
if "wow64_NtQueryInformationToken(" in sec_src:
    blk = sec_src[sec_src.index("wow64_NtQueryInformationToken("):]
    blk = blk[:blk.index("\n}\n")]
    check("wow64/security.c has the NULL-SID guard in wow64_NtQueryInformationToken",
          "if (!sid)" in blk and "owner32->Owner = 0;" in blk and "STATUS_BUFFER_TOO_SMALL" in blk and "sizeof(*owner32)" in blk)
d = dll.read_bytes()
pe = struct.unpack_from("<I", d, 0x3c)[0]
machine = struct.unpack_from("<H", d, pe + 4)[0]
nsec = struct.unpack_from("<H", d, pe + 6)[0]
optsz = struct.unpack_from("<H", d, pe + 20)[0]
secs = []
for i in range(nsec):
    o = pe + 24 + optsz + 40 * i
    secs.append((bytes(d[o:o + 8]).rstrip(b"\0").decode(), struct.unpack_from("<I", d, o + 8)[0], struct.unpack_from("<I", d, o + 12)[0],
                 struct.unpack_from("<I", d, o + 16)[0]))
text = [s for s in secs if s[0] == ".text"]
check("shipped aarch64-windows/wow64.dll is a valid ARM64 PE image", machine == 0xAA64 and bool(text), hex(machine))
if text:
    end = text[0][2] + text[0][1]
    nxt = min((s[2] for s in secs if s[2] > text[0][2]), default=None)
    check(".text ends below the next section", nxt is None or end <= nxt, (hex(end), nxt and hex(nxt)))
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
    print("skip the disassembly: no llvm-objdump")
print("PASS: wow64 token null sid" if ok else "FAILED: wow64 token null sid")
sys.exit(0 if ok else 1)
