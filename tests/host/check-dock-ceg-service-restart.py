#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Madeira Dock's src/scm.c: Valve's client service is looked at once more after its 2 s settle and started again when it died (night round
2026-11-11, G2 S3; Bionic Commando R0GHX7, Mafia II HJZJ1P, 7XG9VK, WFRZ8A: the service reported running, died after the settle, and the host asked it for the job).

Checks: CI runs this check; the app keeps the two report fields; the catalog lists MADEIRA_DOCK_CEG_SERVICE_RESTART (default on); src/scm.c carries the
service-start change and, after it, the restart that follows the settle; the whole host compiles with build/madeira-dock/build.sh's flags where llvm-mingw is at hand.
"""
from pathlib import Path
import re, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-dock-ceg-service-restart.py\n" in wf)
dk = (root / "app/Madeira/MadeiraDock.swift").read_text()
allowed = dk[dk.index("static let reportAllowed: Set<String> = ["):]
allowed = allowed[:allowed.index("]")]
check("the app keeps the two report fields", '"ceg-service-alive-after-settle"' in allowed and '"ceg-service-restarts"' in allowed)
cat = (root / "build/tools/gen-config-catalog.py").read_text()
check("the catalog lists env.MADEIRA_DOCK_CEG_SERVICE_RESTART, default on",
      re.search(r'"env\.MADEIRA_DOCK_CEG_SERVICE_RESTART": \{[^}]*"default": "1"', cat, re.S) is not None)

dock = next((d for d in (root / "madeira-dock", Path.home() / "madeira-bcd/madeira-dock") if (d / "src/scm.c").is_file()), None)
if dock is None:
    print("skip: the Dock source is not at hand (madeira-dock submodule)")
else:
    sc = (dock / "src/scm.c").read_text()
    check("src/scm.c carries the service-start and the restart changes, the restart after the start",
          "madeira-bcd: ceg-service-start-v1" in sc and "madeira-bcd: ceg-service-restart-v1" in sc
          and sc.index("madeira-bcd: ceg-service-start-v1") < sc.index("madeira-bcd: ceg-service-restart-v1"))
    rs = sc[sc.index("        if (!result) o->sleep_ms(SH_SERVICE_SETTLE_MS);\n"):]
    rs = rs[:rs.index("    CloseServiceHandle(service);")]
    check("after the settle the service is looked at again and started again (up to 3 rounds), with both report fields, unless switched off",
          "madeira-bcd: ceg-service-restart-v1" in rs and '!wide_flag(L"MADEIRA_DOCK_CEG_SERVICE_RESTART", L\'0\')' in rs
          and "round < 3" in rs and "StartServiceW(service, 0, NULL)" in rs
          and 'o->event("ceg-service-alive-after-settle", alive);' in rs and 'o->event("ceg-service-restarts", restarts);' in rs, rs[:1500])
    mingw = next((m for m in (root / "toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin",
                              Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin")
                  if (m / "x86_64-w64-mingw32-clang").exists()), None)
    if mingw:
        with tempfile.TemporaryDirectory(prefix="madeira-dock-ceg-restart-") as td:
            t = Path(td)
            b = subprocess.run([str(mingw / "x86_64-w64-mingw32-clang"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-cast-function-type",
                                "-o", str(t / "dockhost.exe")] + sorted(str(f) for f in (dock / "src").glob("*.c")) + ["-ladvapi32"], capture_output=True, text=True)
            check("the host compiles with build/madeira-dock/build.sh's flags", b.returncode == 0 and (t / "dockhost.exe").is_file(), b.stderr[-1500:])
    else:
        print("skip the Dock compile: no llvm-mingw at hand")
print("PASS: Dock CEG service restart" if ok else "FAILED: Dock CEG service restart")
sys.exit(0 if ok else 1)
