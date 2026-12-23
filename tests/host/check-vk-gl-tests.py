#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The shaders of BCD's Vulkan test program (tests/dxtests/vulkan_test.c).

With SPIRV-Tools' library at hand, tools/gen-vk-test-shaders.py assembles vk_cube.spvasm, validates it for Vulkan 1.0 and must write
vk_shaders.h byte for byte.
"""
import subprocess
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[2]
DX = R / "tests/dxtests"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-3000:]) if detail and not cond else ""))
    ok = ok and bool(cond)


def note(text):
    print("note " + text)


# ---------------------------------------------------------------- the Vulkan shaders
hdr = (DX / "vk_shaders.h").read_text()

gen = R / "tools/gen-vk-test-shaders.py"
sys.path.insert(0, str(R / "tools"))
spec = __import__("importlib.util").util.spec_from_file_location("genvk", gen)
genvk = __import__("importlib.util").util.module_from_spec(spec)
spec.loader.exec_module(genvk)
lib = genvk.find_library()
if lib:
    res = subprocess.run([sys.executable, str(gen), "--print"], capture_output=True, text=True)
    check("tools/gen-vk-test-shaders.py assembles and validates vk_cube.spvasm for Vulkan 1.0 (SPIRV-Tools)", res.returncode == 0, res.stderr)
    check("... and writes vk_shaders.h as it is (no pending change)", res.returncode == 0 and res.stdout == hdr)
else:
    note("SPIRV-Tools' library is not here (toolchains/kosmickrisp-host/llvm-22/lib or SPIRV_TOOLS_LIB): the assembly was not assembled again")

sys.exit(0 if ok else 1)
