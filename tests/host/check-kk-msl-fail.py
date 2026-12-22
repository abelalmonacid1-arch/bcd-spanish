#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""KosmicKrisp logs the MSL source Metal refused (build 674; [kk-msl-fail]).

The owner's X-Plane 12 test on build 673 (2026-11-19 18:55) stopped on VK_ERROR_INVALID_SHADER_NV from vkCreateComputePipelines:
Metal refused KosmicKrisp's MSL ("invalid access value 'a' for 'texture2d_ms_array'", "no member named 'write'") and the error
names lines of a "program_source" no log showed. BCD's change in KosmicKrisp's bridge/mtl_compiler.m (the pinned Mesa worktree
build/src/mesa-kosmickrisp, build/pins.txt, tools/src.sh) logs the refused source.

  1. mtl_compiler.m: the dump is called once, inside `if (lib == nil)` after Metal's own error line;
  2. kk_msl_fail_dump cut out of mtl_compiler.m and compiled on the host: a source is logged between begin/end lines with line
     numbers; only the first three calls log; a source longer than 800 lines is cut at 800 and the end line says so;
     a NULL source logs nothing.
  3. mk/checks.txt runs this check.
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
P = KK / "src/kosmickrisp/bridge/mtl_compiler.m"
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-1500:]) if detail and not cond else ""))
    if not cond:
        failures += 1


if not P.exists():
    subprocess.run(["bash", str(R / "tools/src.sh"), "mesa-kosmickrisp"], capture_output=True, text=True)
text = P.read_text() if P.exists() else ""
check(P.exists(), "mtl_compiler.m is in the pinned worktree build/src/mesa-kosmickrisp")
ctx = text[text.index("if (lib == nil) {"):] if "if (lib == nil) {" in text else ""
check(re.search(r'if \(lib == nil\) \{\n\s+fprintf\(stderr, "Failed to create MTLLibrary: %s\\n".*\n\s+kk_msl_fail_dump\(src\);\n\s+\}\n', ctx) is not None
      and text.count("kk_msl_fail_dump(src);") == 1,
      "the dump is called once, inside `if (lib == nil)`, after Metal's own error line", ctx[:400])
m = re.search(r"static void\nkk_msl_fail_dump\(const char \*src\)\n\{.*?\n\}\n", text, re.S)
check(m is not None, "kk_msl_fail_dump() is in mtl_compiler.m")
fn = m.group(0) if m else ""

cc = os.environ.get("CC", "cc")
if not fn or not shutil.which(cc):
    print("skip: no C compiler or no function to compile")
else:
    harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
@FN@
int main(int argc, char **argv)
{
   (void)argc;
   if (!strcmp(argv[1], "null")) { kk_msl_fail_dump(NULL); kk_msl_fail_dump("a\nb"); return 0; }
   if (!strcmp(argv[1], "five")) { for (int i = 0; i < 5; i++) kk_msl_fail_dump("x\ny"); return 0; }
   if (!strcmp(argv[1], "long")) {
      size_t n = 1000; char *s = malloc(n * 4 + 1), *q = s;
      for (size_t i = 0; i < n; i++) q += sprintf(q, "l%zu\n", i);
      kk_msl_fail_dump(s); free(s); return 0;
   }
   kk_msl_fail_dump("#include <metal_stdlib>\nkernel void k() {}\n");
   return 0;
}
'''.replace("@FN@", fn)
    with tempfile.TemporaryDirectory(prefix="kk-msl-") as d:
        c = Path(d) / "t.c"
        c.write_text(harness)
        exe = Path(d) / "t"
        r = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", str(c), "-o", str(exe)], capture_output=True, text=True)
        check(r.returncode == 0, "the function compiles on the host (-Wall -Wextra -Werror)", r.stderr)
        if r.returncode == 0:
            def run(arg):
                return subprocess.run([str(exe), arg], capture_output=True, text=True).stderr.splitlines()
            one = run("one")
            check(one == ["[kk-msl-fail] madeira-bcd begin: the source Metal refused",
                          "[kk-msl-fail]    1: #include <metal_stdlib>", "[kk-msl-fail]    2: kernel void k() {}",
                          "[kk-msl-fail] madeira-bcd end (2 lines)"],
                  "a refused source is logged between begin and end, each line numbered", one)
            five = run("five")
            check(sum(l.endswith("begin: the source Metal refused") for l in five) == 3, "only the first three refusals are logged", five)
            nul = run("null")
            check(sum(l.endswith("begin: the source Metal refused") for l in nul) == 1 and "[kk-msl-fail]    1: a" in nul,
                  "a NULL source logs nothing and does not use up one of the three (the next one is still logged)", nul)
            lg = run("long")
            check(len([l for l in lg if re.match(r"\[kk-msl-fail\] +\d+: ", l)]) == 800 and lg[-1].endswith(", cut at 800)"),
                  "a source longer than 800 lines is cut at 800 and the end line says so", lg[-3:])

wf = (R / "build/obj/build-definition.txt").read_text()
check("python3 tests/host/check-kk-msl-fail.py" in wf, "mk/checks.txt runs this check")

print(("PASS" if not failures else "FAILED") + ": KosmicKrisp logs the MSL Metal refused ([kk-msl-fail])")
sys.exit(1 if failures else 0)
