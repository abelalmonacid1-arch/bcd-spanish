#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Host check of Wine's vkd3d-utils SM1 texld fallback (build 1006: Clear Sky 11PC6B ps_1_1 E7002).

The build checks this after the hlsl fail dump check. In wine/libs/vkd3d/libs/vkd3d-utils/vkd3d_utils_main.c,
D3DCompile2VKD3D retries the known SM1 texld failures (E7002 on ps_1_1..ps_1_3, the texld operand-count E7008
on ps_1_4) once as ps_2_0, keeps the original failure otherwise, and runs the retry after the fail dump.
"""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1200]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (root / "build/obj/build-definition.txt").read_text()

check("CI checks the SM1 texld fallback after hlsl-fail-dump",
      "python3 tests/host/check-vkd3d-sm1-texld.py" in wf
      and wf.index("check-vkd3d-hlsl-fail-dump.py") < wf.index("check-vkd3d-sm1-texld.py"))

src = root / "wine/libs/vkd3d/libs/vkd3d-utils/vkd3d_utils_main.c"
if not src.is_file():
    print("skip: wine source not at hand")
else:
    once = src.read_text()
    check("retries the known SM1 texld failures as ps_2_0 and preserves failure otherwise",
          'hlsl_info->profile = "ps_2_0";' in once
          and 'profile[5] < \'1\' || profile[5] > \'4\'' in once
          and 'E7008: Invalid source parameter count 2 for instruction' in once
          and 'profile[5] == \'4\' ? "E7008" : "E7002"' in once
          and 'strstr(*messages, "\\"texld\\"")' in once
          and once.count("madeira_hlsl_sm1_texld_fallback(&compile_info") == 1
          and once.index("madeira_hlsl_fail_dump(&compile_info") < once.index("madeira_hlsl_sm1_texld_fallback(&compile_info"))

print("PASS: vkd3d-sm1-texld" if ok else "FAILED: vkd3d-sm1-texld")
sys.exit(0 if ok else 1)
