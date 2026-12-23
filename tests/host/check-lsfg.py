#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Lossless Scaling frame generation, Direct3D 11: the shader ids of src/d3d11/d3d11_lsfg.hpp (the dxmt-d3d11-src worktree)
against the app's, the pacing in dxmt/src/winemetal/unix/winemetal_unix.c, and app/Madeira/BCDLossless.swift.
No file of Lossless Scaling is used or needed; no Metal device, no Wine, no iPhone.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import winemetal_fx_kit as kit   # noqa: E402

if not kit.have_sources():
    print(f"SKIP: no dxmt sources at {kit.SRC} (check out the submodule or set DXMT_SRC_DIR)")
    sys.exit(0)
failures = []


def check(what, cond):
    print(("PASS: " if cond else "FAIL: ") + what)
    if not cond:
        failures.append(what)
    return cond


H = (R / "build/src/dxmt-d3d11-src/src/d3d11/d3d11_lsfg.hpp").read_text()
ids = set()
for table in re.findall(r"inline constexpr Ids k\w+\{([^;]+)\};", H):
    ids |= {int(n) for n in re.findall(r"\d+", table)}
swift = (R / "app/Madeira/BCDLossless.swift").read_text()
_req = swift.index("static let required: [Int] = [") + len("static let required: [Int] = [")
required = {int(n) for n in re.findall(r"\d+", swift[_req:swift.index("]", _req)])}
check("the engine's two layouts name the 48 shader ids 255 to 302, the same the app extracts", ids == set(range(255, 303)) and required == ids)

# ---- pacing in winemetal
src = kit.source()
cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if cc:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        pure = src[src.index("/* lsfgp-pure-begin"):src.index("/* lsfgp-pure-end */")]
        (t / "p.c").write_text("#include <stdio.h>\n" + pure + r'''
static int fails;
static void expect(int c, const char *m) { printf("%s %s\n", c ? "ok  " : "FAIL", m); if (!c) fails++; }
int main(void) {
  int m, s, ok = 1;
  for (m = 0; m <= 4; m++) for (s = -1; s <= 1; s++) ok &= madeira_lsfg_present_mode(m, s, 120) == m && madeira_lsfg_present_mode(m, s, 0) == m;
  expect(ok, "no frames added (1 or less): every mode is the game's own");
  expect(madeira_lsfg_present_mode(3, 2, 120) == 1, "30 with one frame added runs as the 60 limit");
  expect(madeira_lsfg_present_mode(1, 2, 120) == 0, "60 with one added on a 120 Hz screen: the screen's top rate");
  expect(madeira_lsfg_present_mode(3, 4, 120) == 0, "30 with three added on a 120 Hz screen: the screen's top rate");
  expect(madeira_lsfg_present_mode(4, 2, 120) == 0 && madeira_lsfg_present_mode(3, 3, 120) == 0, "80 and 90 have no limit of their own: the screen's top rate");
  expect(madeira_lsfg_present_mode(3, 2, 60) == 0, "30 with one added on a 60 Hz screen: the screen's top rate (60)");
  expect(madeira_lsfg_present_mode(3, 2, 0) == 1 && madeira_lsfg_present_mode(1, 2, 0) == 0, "screen rate not known: 60 as a limit, anything above as the top rate");
  expect(madeira_lsfg_present_mode(0, 3, 120) == 0 && madeira_lsfg_present_mode(2, 3, 120) == 2, "the screen's top rate and no limit stay what they are");
  return fails ? 1 : 0;
}
''')
        b = subprocess.run([cc, "-std=gnu11", "-O1", "-Wall", "-o", str(t / "p"), str(t / "p.c")], capture_output=True, text=True)
        if check("pacing: the mapping compiles on the host", b.returncode == 0):
            r = subprocess.run([str(t / "p")], capture_output=True, text=True)
            print(r.stdout.rstrip())
            check("pacing: the mapping", r.returncode == 0)

# ---- the app
APP = R / "app/Madeira"
if not shutil.which("xcrun"):
    check("xcrun swiftc is here for the Swift part", "--require-swift" not in sys.argv)
else:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "stubs.swift").write_text("""import Foundation
enum BCDSessionTone: Equatable { case normal, soft, good, warm, hot }
struct BCDChoice: Identifiable, Equatable { var id: String; var title: String }
struct BCDMenuRow: Identifiable, Equatable {
    enum Kind: Equatable { case toggle(Bool); case choice([BCDChoice], selected: String); case note(BCDSessionTone) }
    var id: String; var title: String; var detail: String? = nil; var symbol: String? = nil; var kind: Kind
}
struct BCDMenuSection: Identifiable, Equatable { var id: String; var title: String? = nil; var rows: [BCDMenuRow] }
""")
        shutil.copy(R / "tests/host/bcd_lossless_checks.swift", t / "main.swift")
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(t / "run"), str(t / "main.swift"), str(t / "stubs.swift"),
                            str(APP / "BCDLossless.swift")], capture_output=True, text=True)
        if check("BCDLossless.swift and its harness compile on the host", r.returncode == 0):
            r = subprocess.run([str(t / "run")], capture_output=True, text=True)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL"):
                    print(line)
            check(f"the Swift harness: {sum(1 for l in r.stdout.splitlines() if l.startswith('PASS'))} checks, none failing",
                  r.returncode == 0 and "ALL PASS" in r.stdout)
        else:
            print((r.stdout + r.stderr)[-2500:])

print("FAILED: Lossless Scaling frame generation" if failures else "PASS: Lossless Scaling frame generation")
sys.exit(1 if failures else 0)
