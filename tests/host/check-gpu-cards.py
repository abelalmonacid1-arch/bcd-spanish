#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
""""Look like this GPU" (round 603): the graphics card a game is told it has, chosen per game.

BCD reports Apple's GPU (106B:0001) to every game, or a GeForce RTX 3060 (10DE:2544) when the game's NVIDIA switch is on.
A game's line `gpu-card` now picks another: NVIDIA GeForce RTX 3060, AMD Radeon RX 6700 XT or RX 580, Intel UHD Graphics 630
or Arc A770, or Apple's own on purpose. The same name, maker and model reach DXGI (Direct3D 10, 11 and 12) and Direct3D 9
through DXMT's own dxgi.custom* and d3d9.custom* options, and Windows' own adapter (EnumDisplayDevices, the registry, SetupAPI,
D3DKMT) through MADEIRA_GPU_VENDOR, MADEIRA_GPU_DEVICE and MADEIRA_GPU_NAME, which build/win32u-unix/sysparams_ios.c reads.
Video memory is the game's `vram-mb` line (a row of its own on the game page).

  check-gpu-cards.py [--require-swift]
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)[-2500:]) if detail and not cond else ""))
    if not cond:
        failures += 1


harness = (R / "tests/host/bcd_gpu_cards_checks.swift").read_text()
sysparams = (R / "build/win32u-unix/sysparams_ios.c").read_text()


# ---- behaviour ---------------------------------------------------------------------------------------------
SWIFTC = shutil.which("swiftc")
if not SWIFTC:
    check(not args.require_swift, "swiftc for the behaviour checks", "not found")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-gpu-cards-") as tmp:
        main = Path(tmp) / "main.swift"
        main.write_text(harness)
        exe = Path(tmp) / "check"
        r = subprocess.run([SWIFTC, "-O", str(APP / "BCDGPUCards.swift"), str(main), "-o", str(exe)], capture_output=True, text=True)
        check(r.returncode == 0, "the cards' behaviour checks compile on the host", r.stderr or r.stdout)
        if r.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL") or line.startswith("ALL"):
                    print("  " + line)
            check(r.returncode == 0, "the cards behave as described", r.stdout + r.stderr)

CC = shutil.which("clang") or shutil.which("cc")
if not CC:
    check(not args.require_swift, "a C compiler for win32u's identity functions", "not found")
else:
    start = sysparams.index('/* madeira-bcd (2026-10-25, round 603): "Look like this GPU"')
    end = sysparams.index("/* Every game shares one prefix")
    cut = sysparams[start:end]
    program = ('#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\ntypedef unsigned short UINT16;\n'
               'static const char *gpu_device_name( UINT16 vendor, UINT16 device, const char *default_name ) { (void)vendor; (void)device; return default_name; }\n'
               + cut +
               '\nint main(void)\n{\n    UINT16 v = 0, d = 0;\n    const char *picked;\n    ios_virtual_gpu_ids( &v, &d );\n'
               '    picked = ios_gpu_pick_name();\n'
               '    printf( "%04x:%04x name=%s picked=%s\\n", v, d, ios_virtual_gpu_name( v, d ), picked ? picked : "(none)" );\n    return 0;\n}\n')
    with tempfile.TemporaryDirectory(prefix="bcd-gpu-c-") as tmp:
        src = Path(tmp) / "pick.c"
        src.write_text(program)
        exe = Path(tmp) / "pick"
        r = subprocess.run([CC, "-Wall", "-Werror", "-Wno-unused-function", "-Wno-unused-const-variable", str(src), "-o", str(exe)], capture_output=True, text=True)
        check(r.returncode == 0, "win32u's identity functions compile on the host", r.stderr or r.stdout)
        if r.returncode == 0:
            def run(env):
                full = {"PATH": "/usr/bin:/bin"}
                full.update(env)
                return subprocess.run([str(exe)], capture_output=True, text=True, env=full).stdout.strip()
            default = "106b:0001 name=BCD Display picked=(none)"
            check(run({}) == default, "no card: Apple's identity and \"BCD Display\", as before", run({}))
            check(run({"DXMT_ENABLE_NVEXT": "1"}) == "10de:2544 name=BCD Display picked=(none)",
                  "the NVIDIA switch: 10DE:2544 (the name comes from the table in the real file)", run({"DXMT_ENABLE_NVEXT": "1"}))
            amd = {"MADEIRA_GPU_VENDOR": "1002", "MADEIRA_GPU_DEVICE": "73df", "MADEIRA_GPU_NAME": "AMD Radeon RX 6700 XT"}
            check(run(amd) == "1002:73df name=AMD Radeon RX 6700 XT picked=AMD Radeon RX 6700 XT", "a picked card: its ids and its name", run(amd))
            check(run({**amd, "DXMT_ENABLE_NVEXT": "1"}).startswith("1002:73df"), "a picked card wins over the NVIDIA switch")
            nameless = {"MADEIRA_GPU_VENDOR": "8086", "MADEIRA_GPU_DEVICE": "3e92"}
            check(run(nameless) == "8086:3e92 name=BCD Display picked=(none)", "a card without a name takes the table's (here the default)", run(nameless))
            for bad in ({"MADEIRA_GPU_VENDOR": "1002"}, {"MADEIRA_GPU_DEVICE": "73df"}, {"MADEIRA_GPU_VENDOR": "zz", "MADEIRA_GPU_DEVICE": "73df"},
                        {"MADEIRA_GPU_VENDOR": "1002", "MADEIRA_GPU_DEVICE": "73dfx"}, {"MADEIRA_GPU_VENDOR": "0", "MADEIRA_GPU_DEVICE": "1"},
                        {"MADEIRA_GPU_VENDOR": "10002", "MADEIRA_GPU_DEVICE": "1"}, {"MADEIRA_GPU_VENDOR": "1002", "MADEIRA_GPU_DEVICE": "10000"},
                        {"MADEIRA_GPU_VENDOR": "", "MADEIRA_GPU_DEVICE": ""}):
                check(run({**bad, "MADEIRA_GPU_NAME": "Evil"}) == default, f"a half or malformed pick is ignored: {bad}", run(bad))

if failures:
    print(f"{failures} FAILED")
    sys.exit(1)
print("PASS: Look like this GPU")
