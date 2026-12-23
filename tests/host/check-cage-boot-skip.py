#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_CAGE_RELEASE = 2 (build 651; build/ntdll-unix/virtual_ios.c ios_cage_boot_skip).

The Last of Us Part I (build 650, the owner's start of 2026-11-10 09:05 with env.MADEIRA_CAGE_RELEASE = 1 by hand): the band ran out
while the first level loaded, mode 1 handed the 8 GB V8 cage holdback to Wine at 1:10, and three seconds later the host's allocator had
no room ("NSMallocException ... AGXG18PFamilyBuffer"). Mode 2 never holds the 8 GB, so the kernel shares it between Wine's views and the
host from the start.
"""
import os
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


src = (root / "build/ntdll-unix/virtual_ios.c").read_text()
fn = src[src.index("static int ios_cage_boot_skip( void )\n{"):]
fn = fn[:fn.index("\n}\n") + 3]

cc = shutil.which("cc") or shutil.which("clang")
if not cc:
    check("a host C compiler is there to run the key", False)
else:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "k.c").write_text("#include <stdlib.h>\n#include <stdio.h>\n" + fn + """
int main(int argc, char **argv) { (void)argc; (void)argv; printf("%d\\n", ios_cage_boot_skip()); return 0; }
""")
        b = subprocess.run([cc, "-O1", "-Wall", "-Werror", str(t / "k.c"), "-o", str(t / "k")], capture_output=True, text=True)
        check("the key builds on the host", b.returncode == 0, b.stderr)
        if b.returncode == 0:
            got = {}
            for v in (None, "", "0", "1", "2", "21", " 2", "2 "):
                env = {k: x for k, x in os.environ.items() if k != "MADEIRA_CAGE_RELEASE"}
                if v is not None:
                    env["MADEIRA_CAGE_RELEASE"] = v
                got[v] = subprocess.run([str(t / "k")], capture_output=True, text=True, env=env).stdout.strip()
            want = {None: "0", "": "0", "0": "0", "1": "0", "2": "1", "21": "0", " 2": "0", "2 ": "0"}
            check("...only exactly \"2\" skips the holdback", got == want, got)


print("PASS: cage-boot-skip" if ok else "FAILED: cage-boot-skip")
sys.exit(0 if ok else 1)
