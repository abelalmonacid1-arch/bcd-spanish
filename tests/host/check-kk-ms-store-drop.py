#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Stores to multisampled storage images in KosmicKrisp for X-Plane 12 (build 675; env.MADEIRA_KK_MS_STORE_DROP = 1).

The owner's X-Plane 12 test on build 674 (2026-11-19 19:51, iPhone18,2) stopped on VK_ERROR_INVALID_SHADER_NV from
vkCreateComputePipelines. Build 674's [kk-msl-fail] log showed the refused shader: a compute pass that reads
a multisampled HDR image and, only where a component is infinite, clamps it to +-65504 and writes it back. Metal has no writable
multisampled texture. BCD's change in KosmicKrisp's compiler/nir_to_msl.c (the pinned Mesa worktree build/src/mesa-kosmickrisp,
build/pins.txt, tools/src.sh) binds such an image read-only and leaves the stores and fences on it out, with MADEIRA_KK_MS_STORE_DROP=1
only.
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
P = KK / "src/kosmickrisp/compiler/nir_to_msl.c"
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-1500:]) if detail and not cond else ""))
    if not cond:
        failures += 1


# ---- 1. nir_to_msl.c ---------------------------------------------------------------------------------------------------
if not P.exists():
    subprocess.run(["bash", str(R / "tools/src.sh"), "mesa-kosmickrisp"], capture_output=True, text=True)
text = P.read_text() if P.exists() else ""
check(P.exists(), "nir_to_msl.c is in the pinned worktree build/src/mesa-kosmickrisp")
helper = text
m1 = re.search(r"static bool\nkk_ms_store_drop_enabled\(void\)\n\{.*?\n\}\n", helper, re.S)
m2 = re.search(r"static bool\nkk_ms_store_dropped\(nir_intrinsic_instr \*instr\)\n\{.*?\n\}\n", helper, re.S)
m3 = re.search(r"static bool\nkk_ms_image\(nir_intrinsic_instr \*instr\)\n\{.*?\n\}\n", helper, re.S)
check(m1 is not None and m2 is not None and m3 is not None,
      "kk_ms_store_drop_enabled(), kk_ms_image() and kk_ms_store_dropped() are in nir_to_msl.c")
fn1 = m1.group(0) if m1 else ""
fn2 = m2.group(0) if m2 else ""
fn3 = m3.group(0) if m3 else ""

# ---- 2. compiled on the host -------------------------------------------------------------------------------------------
cc = os.environ.get("CC", "cc")
if not shutil.which(cc):
    print("skip: no C compiler")
elif fn1 and fn2 and fn3:
    harness = r'''
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
enum { GLSL_SAMPLER_DIM_2D = 1, GLSL_SAMPLER_DIM_MS = 6 };
enum { GLSL_SAMPLER_DIM_1D = 0 };
enum { nir_intrinsic_bindless_image_store = 1, nir_intrinsic_bindless_image_fence_kk = 2, nir_intrinsic_load_texture_handle_kk = 3 };
/* stand-ins: an instruction's src[0] points at the instruction that made the image handle */
typedef struct nir_intrinsic_instr nir_intrinsic_instr;
typedef struct { nir_intrinsic_instr *parent; } nir_src;
struct nir_intrinsic_instr { int intrinsic; int dim; nir_src src[1]; };
#define nir_intrinsic_image_dim(i) ((i)->dim)
static nir_intrinsic_instr *nir_src_as_intrinsic(nir_src s) { return s.parent; }
@FN1@
@FN3@
@FN2@
int main(int argc, char **argv)
{
   nir_intrinsic_instr ms = { nir_intrinsic_load_texture_handle_kk, GLSL_SAMPLER_DIM_MS, { { NULL } } };
   nir_intrinsic_instr tex_2d = { nir_intrinsic_load_texture_handle_kk, GLSL_SAMPLER_DIM_2D, { { NULL } } };
   /* as kk_nir_lower_textures builds them: the store has the image's dimension, the fence after it has none (1D) */
   nir_intrinsic_instr ms_store = { nir_intrinsic_bindless_image_store, GLSL_SAMPLER_DIM_MS, { { &ms } } };
   nir_intrinsic_instr ms_fence = { nir_intrinsic_bindless_image_fence_kk, GLSL_SAMPLER_DIM_1D, { { &ms } } };
   nir_intrinsic_instr store_2d = { nir_intrinsic_bindless_image_store, GLSL_SAMPLER_DIM_2D, { { &tex_2d } } };
   nir_intrinsic_instr fence_2d = { nir_intrinsic_bindless_image_fence_kk, GLSL_SAMPLER_DIM_1D, { { &tex_2d } } };
   if (argc > 1 && !strcmp(argv[1], "many")) {
      int n = 0;
      for (int i = 0; i < 12; i++) n += kk_ms_store_dropped(&ms_store);
      printf("dropped=%d\n", n);
      return 0;
   }
   printf("on=%d ms_store=%d ms_fence=%d store_2d=%d fence_2d=%d\n", kk_ms_store_drop_enabled(),
          kk_ms_store_dropped(&ms_store), kk_ms_store_dropped(&ms_fence),
          kk_ms_store_dropped(&store_2d), kk_ms_store_dropped(&fence_2d));
   return 0;
}
'''.replace("@FN1@", fn1).replace("@FN3@", fn3).replace("@FN2@", fn2)
    with tempfile.TemporaryDirectory(prefix="kk-ms-") as d:
        c = Path(d) / "t.c"
        c.write_text(harness)
        exe = Path(d) / "t"
        r = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter", str(c), "-o", str(exe)],
                           capture_output=True, text=True)
        check(r.returncode == 0, "both functions compile on the host (-Wall -Wextra -Werror)", r.stderr)
        if r.returncode == 0:
            def run(value, *args):
                env = dict(os.environ)
                env.pop("MADEIRA_KK_MS_STORE_DROP", None)
                if value is not None:
                    env["MADEIRA_KK_MS_STORE_DROP"] = value
                return subprocess.run([str(exe), *args], capture_output=True, text=True, env=env)
            off = [run(v) for v in (None, "0", "10", " 1", "", "true")]
            check(all(o.stdout.strip() == "on=0 ms_store=0 ms_fence=0 store_2d=0 fence_2d=0" and "[kk-ms-store-drop]" not in o.stderr
                      for o in off),
                  "unset, 0, 10, ' 1', empty and 'true' are off: nothing is left out, no log line",
                  [(o.stdout, o.stderr) for o in off])
            on = run("1")
            check(on.stdout.strip() == "on=1 ms_store=1 ms_fence=1 store_2d=0 fence_2d=0",
                  "1 is on: a multisampled image's store and its fence (no dimension of its own) are left out, a 2D image's are not",
                  on.stdout)
            check(on.stderr.count("MADEIRA_KK_MS_STORE_DROP=1") == 1 and on.stderr.count("a store to a multisampled storage image") == 1,
                  "...one [kk-ms-store-drop] line for the key and one for the left-out store (the fence is not logged)", on.stderr)
            many = run("1", "many")
            check(many.stdout.strip() == "dropped=12" and many.stderr.count("a store to a multisampled storage image") == 8,
                  "every store is left out, the first eight are logged", (many.stdout, many.stderr[-300:]))

print(("PASS" if not failures else "FAILED") + ": KosmicKrisp multisampled storage stores (env.MADEIRA_KK_MS_STORE_DROP)")
sys.exit(1 if failures else 0)
