#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Russell Barton
"""The switch env.MADEIRA_KILL_REAP (process_ios.c ios_kill_reap_enabled), compiled from the source and run per value: only "1" turns it on."""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
src = (root / "build/ntdll-unix/process_ios.c").read_text()
cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
ok = True


def check(what, cond, detail=""):
    global ok
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)[:1500]) if detail and not cond else ""))
    ok = ok and bool(cond)


def cut(text, start, end="\n}\n"):
    at = text.index(start)
    return text[at:text.index(end, at) + len(end)]


# the switch
switch = cut(src, "static int ios_kill_reap_enabled(void)")
if cc:
    with tempfile.TemporaryDirectory() as tmp:
        c, exe = Path(tmp) / "k.c", Path(tmp) / "k"
        c.write_text("#include <stdio.h>\n#include <stdlib.h>\n" + switch +
                     "int main( void ) { printf( \"%d\", ios_kill_reap_enabled() ); return 0; }\n")
        r = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-o", str(exe), str(c)], capture_output=True, text=True)
        check("the switch compiles (-Wall -Wextra -Werror)", r.returncode == 0, r.stderr)
        if r.returncode == 0:
            got = {}
            for v in (None, "", "0", "1", "11", "yes"):
                env = {k: x for k, x in os.environ.items() if k != "MADEIRA_KILL_REAP"}
                if v is not None:
                    env["MADEIRA_KILL_REAP"] = v
                got[v] = subprocess.run([str(exe)], capture_output=True, text=True, env=env).stdout
            check("only '1' turns it on", got == {None: "0", "": "0", "0": "0", "1": "1", "11": "0", "yes": "0"}, got)
else:
    check("a C compiler for the host test", False)


print("PASS: kill-reap switch" if ok else "FAILED: kill-reap switch")
sys.exit(0 if ok else 1)
