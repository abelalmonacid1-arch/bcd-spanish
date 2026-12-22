#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""MADEIRA_DOCK_KEEP_ALIVE = * holds a Dock session while a program of the game's install folder runs (night round 2026-11-11, X2 S2; Control G2CRAR:
the starter Control.exe ended, the host put Steam's entries back 15 s before Control_DX11.exe asked for Steam).

Checks: the catalog says the key takes *; madeira-dock/src/launch.c carries the change (keep-alive-tree-v1 marker, keep_alive_running hands * to
install_tree_running); the resident-helper deny-list extracted from launch.c and built on the host (service, crash reporter, anti-cheat, uninstaller, setup
and redistributable names are denied, a game's own program is not); the whole host compiles with build/madeira-dock/build.sh's flags where llvm-mingw is at
hand.
"""
from pathlib import Path
import re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


cat = (root / "build/tools/gen-config-catalog.py").read_text()
check("the catalog entry of MADEIRA_DOCK_KEEP_ALIVE names the * form", re.search(r'"env\.MADEIRA_DOCK_KEEP_ALIVE": \{[^}]*A single \*', cat, re.S) is not None)

dock = next((d for d in (root / "madeira-dock", Path.home() / "madeira-bcd/madeira-dock") if (d / "src/launch.c").is_file()), None)
if dock is None:
    print("skip: the Dock source is not at hand (madeira-dock submodule)")
else:
    once = (dock / "src/launch.c").read_text()
    MARKER = "madeira-bcd: keep-alive-tree-v1"
    check("launch.c carries the keep-alive-tree change: * goes to install_tree_running, which skips denied names",
          MARKER in once and "static bool keep_alive_name_denied" in once and "static bool install_tree_running" in once
          and "if (list[0] == L'*' && !list[1]) return install_tree_running();" in once
          and "keep_alive_name_denied(entry.szExeFile)) continue;" in once
          and once.index("static bool install_tree_running") < once.index("static bool keep_alive_running"))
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
        mingw = next((m for m in (root / "toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin",
                                  Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin")
                      if (m / "x86_64-w64-mingw32-clang").exists()), None)
        if mingw:
            b = subprocess.run([str(mingw / "x86_64-w64-mingw32-clang"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-cast-function-type",
                                "-o", str(t / "dockhost.exe")] + sorted(str(f) for f in (dock / "src").glob("*.c")) + ["-ladvapi32"], capture_output=True, text=True)
            check("the host compiles with build/madeira-dock/build.sh's flags", b.returncode == 0 and (t / "dockhost.exe").is_file(), b.stderr[-1500:])
        else:
            print("skip the Dock compile: no llvm-mingw at hand")
print("PASS: Dock keep-alive tree" if ok else "FAILED: Dock keep-alive tree")
sys.exit(0 if ok else 1)
