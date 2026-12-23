#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A Windows Vulkan game's presents go into the frame-time ring (build 702; wine/dlls/win32u/vulkan.c)."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
REQUIRE = "--require-wine" in sys.argv
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-1500:]) if detail and not cond else ""))
    ok = ok and bool(cond)


wine = Path(os.environ.get("WINE_SRC", R / "wine"))
vulkan_c = wine / "dlls/win32u/vulkan.c"
if not vulkan_c.is_file():
    print("SKIP: no Wine sources (check out the wine submodule, or set WINE_SRC)" if not REQUIRE else "FAIL: no Wine sources")
    if REQUIRE:
        ok = False
else:
    # 1. the block in win32u_vkQueuePresentKHR
    src = vulkan_c.read_text()
    anchor = "    res = device->p_vkQueuePresentKHR( queue->host.queue, present_info );\n"
    i = src.index(anchor) + len(anchor)
    block = src[i:src.index("\n    }\n", i) + 7]
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)

        # 2. the block compiled: pushes per accepted present, none for an error, skipped without the ring
        harness = tmp / "h.c"
        harness.write_text(
            "#include <stdio.h>\n"
            "typedef enum { VK_ERROR_OUT_OF_DATE_KHR = -1000001004, VK_ERROR_DEVICE_LOST = -4, VK_SUCCESS = 0,\n"
            "               VK_SUBOPTIMAL_KHR = 1000001003 } VkResult;\n"
            "extern int pushes;\n"
            "static void present(VkResult res)\n{\n" + block + "}\n"
            "int main(void) {\n"
            "  VkResult seq[] = { VK_SUCCESS, VK_SUBOPTIMAL_KHR, VK_ERROR_OUT_OF_DATE_KHR, VK_SUCCESS, VK_ERROR_DEVICE_LOST };\n"
            "  for (unsigned i = 0; i < sizeof seq / sizeof seq[0]; i++) present(seq[i]);\n"
            "  printf(\"%d\\n\", pushes); return 0; }\n")
        # The ring in a file of its own, as in the app (BCDFrameRing.c is not the translation unit of win32u's vulkan.c).
        (tmp / "ring.c").write_text("int pushes;\nvoid bcd_frame_ring_push(void) { pushes++; }\n")
        (tmp / "noring.c").write_text("int pushes = -1;\n")
        outs = {}
        for name, extra in (("with", [str(tmp / "ring.c")]), ("without", [str(tmp / "noring.c"), "-Wl,-U,_bcd_frame_ring_push"])):
            exe = tmp / f"h-{name}"
            cc = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Werror", "-o", str(exe), str(harness)] + extra, capture_output=True, text=True)
            outs[name] = subprocess.run([str(exe)], capture_output=True, text=True).stdout.strip() if cc.returncode == 0 else cc.stderr
        check("compiled: three accepted presents of five push three times (errors push nothing)", outs["with"] == "3", outs)
        check("compiled: a link without the app's ring skips the call and runs", outs["without"] == "-1", outs)


print("PASS: Vulkan presents in the frame ring" if ok else "FAIL: Vulkan presents in the frame ring")
sys.exit(0 if ok else 1)
