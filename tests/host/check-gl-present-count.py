#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A GL game's frames count as presents (OpenGL, build 632; dxmt/src/winemetal/unix/winemetal_unix.c, app/Madeira/Winios/WiniosGL.m).

madeira_get_present_count() (winemetal) is what the HUD, the launch checks that wait for a first frame, the Dock's starting screen, the
pause logic and the engine's census read. The winios OpenGL presenter does not go through winemetal, so its frames are added to that
getter: a weak import of madeira_gl_present_count() (0 without a GL game, so the getter answers what it did).
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-1500:]) if detail and not cond else ""))
    ok = ok and bool(cond)


def pinned_source():
    p = R / "dxmt/src/winemetal/unix/winemetal_unix.c"
    if p.is_file():
        return p.read_text()
    if os.environ.get("WINEMETAL_SRC"):
        return Path(os.environ["WINEMETAL_SRC"]).read_text()
    # a developer machine: the fork's local bare copy at the commit the tree pins
    bare = Path.home() / "madeira-local/kaynak/dxmt.git"
    if bare.is_dir():
        pin = subprocess.run(["git", "-C", str(R), "ls-tree", "HEAD", "dxmt"], capture_output=True, text=True).stdout.split()
        if len(pin) >= 3:
            r = subprocess.run(["git", "-C", str(bare), "show", f"{pin[2]}:src/winemetal/unix/winemetal_unix.c"], capture_output=True, text=True)
            if r.returncode == 0:
                return r.stdout
    return None


wm = pinned_source()
if wm is None:
    print("SKIP: no dxmt sources (check out the submodule, or set WINEMETAL_SRC)")
else:
    with tempfile.TemporaryDirectory() as t:
        getter = wm[wm.index("uint64_t madeira_get_present_count(void) {"):]
        getter = getter[:getter.index("\n}\n") + 3]
        # compiled
        harness = Path(t) / "h.c"
        harness.write_text("#include <stdatomic.h>\n#include <stdint.h>\n#include <stdio.h>\nstatic _Atomic uint64_t g_madeira_present_count = 100;\n"
                           + getter + "\n#ifdef WITH_GL\nuint64_t madeira_gl_present_count(void) { return 7; }\n#endif\n"
                           "int main(void) { printf(\"%llu\\n\", (unsigned long long)madeira_get_present_count()); return 0; }\n")
        outs = {}
        for name, extra in (("with", ["-DWITH_GL"]), ("without", ["-Wl,-U,_madeira_gl_present_count"])):
            exe = Path(t) / f"h-{name}"
            cc = subprocess.run(["cc", "-std=gnu11", "-Wall", "-o", str(exe), str(harness)] + extra, capture_output=True, text=True)
            outs[name] = (subprocess.run([str(exe)], capture_output=True, text=True).stdout.strip() if cc.returncode == 0 else cc.stderr)
        check("with WiniosGL's count the getter adds it (100 + 7)", outs["with"] == "107", outs)
        check("without it (a link without WiniosGL.m) the getter answers its own count (100)", outs["without"] == "100", outs)

print("PASS: GL present count" if ok else "FAIL: GL present count")
sys.exit(0 if ok else 1)
