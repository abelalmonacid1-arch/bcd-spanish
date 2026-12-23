#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Blending on SNORM color formats in KosmicKrisp for X-Plane 12's Vulkan renderer (build 673; env.MADEIRA_KK_SNORM_BLEND = 1).

The owner's X-Plane 12 test on build 672 (2026-11-19, iPhone18,2) got past Chromium and stopped on X-Plane's own assertion:
"Format r16s used as a blended color attachment but doesn't support blending capability" (gfx_vk_pipeline_graphics.cpp:862,
then __fastfail). KosmicKrisp holds VK_FORMAT_FEATURE_2_COLOR_ATTACHMENT_BLEND_BIT back for every SNORM format while Khronos
issue 4293 is open, although it blends in the fragment shader (nir_lower_blend, which handles SNORM targets).
BCD's change in KosmicKrisp's kk_image.c (the pinned Mesa worktree build/src/mesa-kosmickrisp, build/pins.txt, tools/src.sh) reports
the bit for SNORM formats with MADEIRA_KK_SNORM_BLEND=1 only.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
KK = R / "build/src/mesa-kosmickrisp"
P = KK / "src/kosmickrisp/vulkan/kk_image.c"
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-1500:]) if detail and not cond else ""))
    if not cond:
        failures += 1


# ---- 1. kk_image.c ------------------------------------------------------------------------------------------------------
if not P.exists():
    subprocess.run(["bash", str(R / "tools/src.sh"), "mesa-kosmickrisp"], capture_output=True, text=True)
text = P.read_text() if P.exists() else ""
m = re.search(r"static bool\nkk_snorm_blend_enabled\(void\)\n\{.*?\n\}\n", text, re.S)
fn = m.group(0) if m else ""
check(bool(fn), "kk_image.c has kk_snorm_blend_enabled()", P)

# ---- 2. compiled on the host ---------------------------------------------------------------------------------------
cc = os.environ.get("CC", "cc")
if not shutil.which(cc):
    print("skip: no C compiler")
elif fn:
    harness = r'''
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
@FN@
enum { BLEND = 1 };
static int is_snorm(int f) { return f == 2; }   /* stand-ins: 1 unorm, 2 snorm, 3 float */
static unsigned features(int f)
{
   unsigned features = 0;
   if (!is_snorm(f) || kk_snorm_blend_enabled())
      features |= BLEND;
   return features;
}
int main(int argc, char **argv)
{
   if (argc > 1 && !strcmp(argv[1], "twice")) {
      int a = kk_snorm_blend_enabled();
      setenv("MADEIRA_KK_SNORM_BLEND", a ? "0" : "1", 1);
      printf("first=%d second=%d\n", a, kk_snorm_blend_enabled());
      return 0;
   }
   printf("on=%d unorm=%u snorm=%u float=%u\n", kk_snorm_blend_enabled(), features(1), features(2), features(3));
   return 0;
}
'''.replace("@FN@", fn)
    with tempfile.TemporaryDirectory(prefix="kk-snorm-") as d:
        c = Path(d) / "t.c"
        c.write_text(harness)
        exe = Path(d) / "t"
        r = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", str(c), "-o", str(exe)], capture_output=True, text=True)
        check(r.returncode == 0, "the function and the harness's copy of the blend condition compile on the host (-Wall -Wextra -Werror)", r.stderr)
        if r.returncode == 0:
            def run(value, *args):
                env = dict(os.environ)
                env.pop("MADEIRA_KK_SNORM_BLEND", None)
                if value is not None:
                    env["MADEIRA_KK_SNORM_BLEND"] = value
                return subprocess.run([str(exe), *args], capture_output=True, text=True, env=env)
            off = [run(v) for v in (None, "0", "10", " 1", "", "true")]
            check(all(o.stdout.strip() == "on=0 unorm=1 snorm=0 float=1" and "[kk-snorm-blend]" not in o.stderr for o in off),
                  "unset, 0, 10, ' 1', empty and 'true' are off: a SNORM format has no blend bit, the others keep it, no log line",
                  [(o.stdout, o.stderr) for o in off])
            on = run("1")
            check(on.stdout.strip() == "on=1 unorm=1 snorm=1 float=1" and on.stderr.count("[kk-snorm-blend]") == 1,
                  "1 is on: SNORM formats get the blend bit too, and one [kk-snorm-blend] line", (on.stdout, on.stderr))
            t1, t0 = run("1", "twice"), run(None, "twice")
            check(t1.stdout.strip() == "first=1 second=1" and t0.stdout.strip() == "first=0 second=0",
                  "the first answer is kept (the key is read once per process)", (t1.stdout, t0.stdout))

print(("PASS" if not failures else "FAILED") + ": KosmicKrisp SNORM blending (env.MADEIRA_KK_SNORM_BLEND)")
sys.exit(1 if failures else 0)
