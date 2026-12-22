#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A Windows Vulkan game's presents go into the frame-time ring (build 702; wine/dlls/win32u/vulkan.c).

Checks:
  1. Wine's win32u/vulkan.c has the frame-ring block once, inside win32u_vkQueuePresentKHR, right after the host's vkQueuePresentKHR and
     before the per-swapchain loop; the function takes no lock of its own; the push is a weak import, only for an accepted present;
  2. the block, compiled on the host: one push per accepted present (VK_SUCCESS, VK_SUBOPTIMAL_KHR), none for an error, and a link
     without the app's ring (the weak import undefined) skips the call;
  3. wiring: win32u-unix compiles vulkan.c through vulkan_ios.c, the app has the ring, the HUD and the session read it, and CI runs this
     check and looks for the block's marker.

    tests/host/check-vk-present-ring.py [--require-wine]     WINE_SRC=<wine tree> to name another tree
"""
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
    check("the frame-ring block is in win32u/vulkan.c once", src.count("madeira-bcd frame ring (Vulkan)") == 1)
    anchor = "    res = device->p_vkQueuePresentKHR( queue->host.queue, present_info );\n"
    i = src.index(anchor) + len(anchor)
    block = src[i:src.index("\n    }\n", i) + 7]
    fn = src[src.index("static VkResult win32u_vkQueuePresentKHR("):]
    fn = fn[:fn.index("\n}\n")]
    check("the block is inside win32u_vkQueuePresentKHR, right after the host's present, before the per-swapchain loop",
          "madeira-bcd frame ring (Vulkan)" in block and block in fn and fn.index(anchor) + len(anchor) == fn.index(block)
          and fn.index(block) < fn.index("client_surface_present( surface->client );"), block)
    check("win32u_vkQueuePresentKHR takes no lock of its own: the Pause gate can wait in the push (surfaces_lock is only taken inside client_surface_present)",
          "pthread_mutex_lock" not in fn and "surfaces_lock" not in fn, fn)
    check("the push is a weak import, only for an accepted present",
          "extern void bcd_frame_ring_push(void) __attribute__((weak_import));" in block and "if (res >= VK_SUCCESS)" in block
          and "if (bcd_frame_ring_push)" in block)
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

# 3. wiring
vk_ios = (R / "build/win32u-unix/vulkan_ios.c").read_text()
build = (R / "build/win32u-unix/build.sh").read_text()
check("win32u-unix compiles Wine's vulkan.c through vulkan_ios.c",
      '#include "../../wine/dlls/win32u/vulkan.c"' in vk_ios and 'compile_one "$BUILD_DIR/vulkan_ios.c" "vulkan"' in build)
ring = (R / "app/Madeira/BCDFrameRing.c").read_text()
pbx = (R / "app/Madeira.xcodeproj/project.pbxproj").read_text()
check("the app defines the ring's push and builds it", "void bcd_frame_ring_push(void) {" in ring and "BCDFrameRing.c in Sources" in pbx)
gl = (R / "app/Madeira/Winios/WiniosGL.m").read_text()
surf = (R / "build/win32u-unix/vulkan_surface_ios.c").read_text()
check("the present note under surfaces_lock stays a plain count (no ring push, no Pause gate there)",
      "madeira_vulkan_present_note();" in surf and "bcd_frame_ring_push" not in surf
      and "atomic_fetch_add_explicit(&vulkan_present_count, 1, memory_order_relaxed);" in gl)
hud = (R / "app/Madeira/BCDHUDLive.swift").read_text()
check("the HUD's FPS comes from the ring", "bcd_frame_ring_drain(" in hud and "d.fps = BCDFrameMath.fps(frames, now: now)" in hud)
wf = (R / "build/obj/build-definition.txt").read_text()
check("CI runs this check and looks for the block's marker",
      "python3 tests/host/check-vk-present-ring.py --require-wine" in wf
      and 'grep -q "madeira-bcd frame ring (Vulkan)" wine/dlls/win32u/vulkan.c' in wf)

print("PASS: Vulkan presents in the frame ring" if ok else "FAIL: Vulkan presents in the frame ring")
sys.exit(0 if ok else 1)
