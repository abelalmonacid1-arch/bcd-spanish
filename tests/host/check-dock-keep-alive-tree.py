#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""MADEIRA_DOCK_KEEP_ALIVE = * holds a Dock session while a program of the game's install folder runs (night round 2026-11-11, X2 S2; Control G2CRAR:
the starter Control.exe ended, the host put Steam's entries back 15 s before Control_DX11.exe asked for Steam).
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


dock = next((d for d in (root / "madeira-dock", Path.home() / "madeira-bcd/madeira-dock") if (d / "src/launch.c").is_file()), None)
if dock is None:
    print("skip: the Dock source is not at hand (madeira-dock submodule)")
else:
    once = (dock / "src/launch.c").read_text()
    with tempfile.TemporaryDirectory(prefix="madeira-dock-keep-alive-tree-") as td:
        t = Path(td)
        fn = once[once.index("static bool keep_alive_name_denied"):once.index("static bool install_tree_running")]
        harness = ("#include <stdbool.h>\n#include <stddef.h>\n#include <stdio.h>\n#include <wchar.h>\n#include <wctype.h>\n" + fn +
                   "int main(void){ const wchar_t *n[] = {L\"SteamService.exe\", L\"CrashReporter.exe\", L\"easyanticheat.exe\", L\"unins000.exe\", "
                   "L\"DXSETUP.exe\", L\"vc_redist.x64.exe\", L\"Control_DX11.exe\", L\"Control.exe\", L\"Game.exe\"};\n"
                   "for (size_t i = 0; i < sizeof n / sizeof n[0]; ++i) printf(\"%d\", keep_alive_name_denied(n[i]) ? 1 : 0); printf(\"\\n\"); return 0; }\n")
        cc = shutil.which("cc") or shutil.which("clang")
        if cc:
            (t / "h.c").write_text(harness)
            b = subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", str(t / "h.c"), "-o", str(t / "h")], capture_output=True, text=True)
            check("the deny-list builds on the host", b.returncode == 0, b.stderr[-1000:])
            if b.returncode == 0:
                out = subprocess.run([str(t / "h")], capture_output=True, text=True).stdout.strip()
                check("services, reporters, anti-cheat, uninstallers, setups and redistributables are denied; the game's own programs are not", out == "111111000", out)
print("PASS: Dock keep-alive tree" if ok else "FAILED: Dock keep-alive tree")
sys.exit(0 if ok else 1)
