#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""opengl32: get_unix_sync(NULL) is NULL (round 707, M3 S2; DOOM 3: BFG Edition 705H3D); no Wine runs.

get_unix_sync in the Wine tree's dlls/opengl32/unix_private.h (WINE_SRC, the wine submodule or ~/madeira-bcd/wine; skipped without one),
compiled on the host with a model struct, maps NULL to NULL and any other handle to its unix_handle. CI runs this check.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


wf = (root / "build/obj/build-definition.txt").read_text()
wine = next((w for w in (Path(os.environ["WINE_SRC"]) if os.environ.get("WINE_SRC") else None, root / "wine", Path.home() / "madeira-bcd/wine")
             if w and (w / "dlls/opengl32/unix_private.h").is_file()), None)
check("CI runs this check", "python3 tests/host/check-gl-null-sync.py" in wf)
if not wine:
    print("SKIP: no Wine tree (WINE_SRC)")
else:
    src = (wine / "dlls/opengl32/unix_private.h").read_text()
    check("the change is in unix_private.h", "madeira-bcd (round 707, M3 S2)" in src)
    tmp = Path(tempfile.mkdtemp(prefix="madeira-gl-sync-"))
    fn = src[src.index("static inline GLsync get_unix_sync( GLsync sync )"):]
    fn = fn[:fn.index("\n}\n") + 3]
    prog = ("#include <stdint.h>\n#include <stdio.h>\n#include <stddef.h>\ntypedef uintptr_t UINT_PTR;\ntypedef uint64_t UINT64;\n"
            "struct opengl_sync { UINT64 unix_handle; };\ntypedef struct opengl_sync *GLsync;\n" + fn +
            "int main(void) { struct opengl_sync s = { 0x1234 }; printf(\"%d %d\\n\", get_unix_sync(NULL) == NULL, get_unix_sync(&s) == (GLsync)(UINT_PTR)0x1234); return 0; }\n")
    (tmp / "m.c").write_text(prog)
    b = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Werror", "-o", str(tmp / "m"), str(tmp / "m.c")], capture_output=True, text=True)
    check("the function compiles on the host", b.returncode == 0, b.stderr)
    if b.returncode == 0:
        out = subprocess.run([str(tmp / "m")], capture_output=True, text=True).stdout.strip()
        check("NULL maps to NULL and a handle to its unix_handle", out == "1 1", out)
print("PASS: opengl32 NULL sync" if ok else "FAIL: opengl32 NULL sync")
sys.exit(0 if ok else 1)
