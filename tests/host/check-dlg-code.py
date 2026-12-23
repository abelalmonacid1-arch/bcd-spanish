#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The code that showed a message box ([dlg-code]; env.MADEIRA_DIALOG_CODE_DUMP = 1, default off, log only; build 641).

The Last of Us Part I (builds 638 to 640) destroys its Direct3D 12 device and shows "a GPU supporting D3D_FEATURE_LEVEL_12_0 or higher is
required" after reading BCD's answers; the log does not say which answer it rejects. With the key on, the first two message boxes of a start
print the game's saved registers, its stack, the return addresses into the program and the code before them (virtual_ios.c,
madeira_dialog_code_dump, called from win32u's window naming in driver_ios.c).
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:1500])


# ---------------------------------------------------------------- the call-site test, on the host
header = root / "build/ntdll-unix/ios_dlg_code.h"
calls = {
    "e8 rel32": "9090" + "e8" + "d2792620",
    "ff 15 rip": "90" + "ff15" + "f9bcc501",
    "ff 90 reg+disp32": "90" + "ff90" + "88000000",
    "ff 94 sib disp32": "ff94" + "24" + "88000000",
    "ff 50 reg+disp8": "90909090" + "ff50" + "08",
    "ff 54 sib disp8": "909090" + "ff54" + "2408",
    "ff d0 call rax": "9090909090" + "ffd0",
    "41 ff d3 call r11": "90909090" + "41ffd3",
    "ff 10 call [rax]": "9090909090" + "ff10",
    "ff 14 sib call [base+index]": "90909090" + "ff14" + "c8",
}
not_calls = {
    "plain data": "00000000000000",
    "a pointer": "4010260100000000"[:14],
    "mov rax, rbx; ret": "90909090" + "4889d8",
    "jmp rel32": "9090" + "e9d2792620",
    "ff e0 jmp rax": "9090909090" + "ffe0",
    "ff 25 jmp [rip]": "90" + "ff25" + "f9bcc501",
    "int3s": "cccccccccccccc",
}
cc = shutil.which("cc") or shutil.which("clang")
if cc:
    with tempfile.TemporaryDirectory() as tmp:
        c = Path(tmp) / "t.c"
        exe = Path(tmp) / "t"
        rows = []
        for name, hx in list(calls.items()) + list(not_calls.items()):
            b = bytes.fromhex(hx)
            assert len(b) == 7, (name, hx)
            rows.append('    { "%s", { %s }, %d },' % (name, ", ".join("0x%02x" % x for x in b), 1 if name in calls else 0))
        c.write_text('#include <stdio.h>\n#include "ios_dlg_code.h"\n'
                     "struct t { const char *name; unsigned char b[7]; int want; };\n"
                     "static const struct t cases[] = {\n" + "\n".join(rows) + "\n};\n"
                     "int main(void) { int bad = 0; for (unsigned i = 0; i < sizeof cases / sizeof cases[0]; i++) {\n"
                     "  int got = ios_dlg_call_site( cases[i].b ); if (got != cases[i].want) { printf(\"%s: got %d\\n\", cases[i].name, got); bad = 1; } }\n"
                     "  return bad; }\n")
        b = subprocess.run([cc, "-Wall", "-Werror", "-I", str(header.parent), "-o", str(exe), str(c)], capture_output=True, text=True)
        check("ios_dlg_code.h compiles on the host with -Wall -Werror", b.returncode == 0, b.stderr)
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            check("every call form ends a return address (%d), and data, jumps and other instructions do not (%d)"
                  % (len(calls), len(not_calls)), r.returncode == 0, r.stdout)
else:
    print("skip the host run: no C compiler")

# ---------------------------------------------------------------- the log disassembler
tool = subprocess.run([sys.executable, str(root / "tools/jumbo-code-disasm.py"), "--selftest"], capture_output=True, text=True)
check("tools/jumbo-code-disasm.py reads [dlg-code] rows (its selftest)", tool.returncode == 0, tool.stdout + tool.stderr)

print("PASS: dialog code dump" if ok else "FAILED: dialog code dump")
sys.exit(0 if ok else 1)
