#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Dock CEG: a Steam client service start of -1 in a service manager the Dock host started gets one fresh services.exe and one more start
(madeira-dock/src/scm.c; round 714, agent F1 S3; CEG class A: 066P0C, CSP7E6, CT98X6, NS4R70, EYCX54, PKTC7C).

Checks: the build runs this check; the app keeps the three report fields; the catalog lists MADEIRA_DOCK_CEG_SCM_RESTART (default on); in the
Dock's scm.c the block runs only after a -1, only for a manager this host started and only without the key's 0; the whole host compiles with
build/madeira-dock/build.sh's flags where llvm-mingw is at hand.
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
check("the build runs this check", "python3 tests/host/check-dock-ceg-scm-restart.py" in wf)
dk = (root / "app/Madeira/MadeiraDock.swift").read_text()
allowed = dk[dk.index("static let reportAllowed: Set<String> = ["):]
allowed = allowed[:allowed.index("]")]
check("the app keeps the three report fields",
      all('"%s"' % f in allowed for f in ("ceg-scm-restarted", "ceg-scm-restart-error", "ceg-service-start-after-restart")))
cat = (root / "build/tools/gen-config-catalog.py").read_text()
check("the catalog lists env.MADEIRA_DOCK_CEG_SCM_RESTART, default on",
      re.search(r'"env\.MADEIRA_DOCK_CEG_SCM_RESTART": \{[^}]*"default": "1"', cat, re.S) is not None)

dock = next((d for d in (root / "madeira-dock", Path.home() / "madeira-bcd/madeira-dock") if (d / "src/scm.c").is_file()), None)
if dock is None:
    print("skip: the Dock source is not at hand (madeira-dock submodule)")
else:
    scm = (dock / "src/scm.c").read_text()
    start = scm.find("    if (registered && !wide_flag(L\"MADEIRA_DOCK_CEG_SERVICE_START\", L'0')) {\n")
    end = scm.find("    return sh_ceg_scm_result(true, registered);\n", start)
    block = scm[start:end] + "    return sh_ceg_scm_result(true, registered);\n" if start >= 0 and end > start else ""
    check("the block runs only after -1, for a manager this host started, without the key's 0",
          "madeira-bcd: ceg-scm-restart-v1" in block
          and "if (started == -1 && manager_process && !wide_flag(L\"MADEIRA_DOCK_CEG_SCM_RESTART\", L'0')) {" in block
          and block.count("start_manager(") == 1 and block.count("start_client_service(") == 2
          and block.endswith("    CloseServiceHandle(manager);\n    return sh_ceg_scm_result(true, registered);\n"))
    mingw = next((m for m in (root / "toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin",
                              Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin")
                  if (m / "x86_64-w64-mingw32-clang").exists()), None)
    if mingw:
        with tempfile.TemporaryDirectory(prefix="madeira-dock-ceg-scm-") as td:
            t = Path(td)
            b = subprocess.run([str(mingw / "x86_64-w64-mingw32-clang"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-cast-function-type",
                                "-o", str(t / "dockhost.exe")] + sorted(str(f) for f in (dock / "src").glob("*.c")) + ["-ladvapi32"], capture_output=True, text=True)
            check("the host compiles with build/madeira-dock/build.sh's flags", b.returncode == 0 and (t / "dockhost.exe").is_file(), b.stderr[-1500:])
    else:
        print("skip the Dock compile: no llvm-mingw at hand")
print("PASS: Dock CEG services.exe restart" if ok else "FAILED: Dock CEG services.exe restart")
sys.exit(0 if ok else 1)
