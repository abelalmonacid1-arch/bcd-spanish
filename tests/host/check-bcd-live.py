#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Paulo Eduardo Correa (pauloec): the native iPhone Duo interface (Liquid Glass, system tabs, controller navigation, Windows desktop on Home), from thebcd69/bcd-games pull request #43; GPL-3.0-only, modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""BCD's interface: the size its pictures are decoded at (BCDArtFiles.longSide in
app/Madeira/BCDArt.swift) and the preview build (tools/ui-preview.py).

  check-bcd-live.py [--require-swift] [--skip-preview]
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
ap.add_argument("--skip-preview", action="store_true", help="leave out the preview build (it takes the simulator lock)")
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + detail) if detail and not cond else ""))
    if not cond:
        failures += 1


def block(text, header):
    p = text.index(header)
    a = text.index("{", p)
    n, b = 1, a + 1
    while n:
        n += (text[b] == "{") - (text[b] == "}")
        b += 1
    return text[p:b]


# ---- behaviour: BCDArtFiles.longSide ---------------------------------------------------------
art = (APP / "BCDArt.swift").read_text()
SWIFTC = os.environ.get("SWIFTC") or shutil.which("swiftc")
LONGSIDE = r'''
import CoreGraphics
import Foundation
enum BCDArt { enum Fit { case fill, fit } }
enum BCDArtFiles {
FUNCTION
}
var failed = 0
func expect(_ cond: Bool, _ what: String) { print((cond ? "PASS: " : "FAIL: ") + what); if !cond { failed += 1 } }
func long(_ w: CGFloat, _ h: CGFloat, _ fw: CGFloat, _ fh: CGFloat, _ fit: BCDArt.Fit = .fill) -> Int {
    BCDArtFiles.longSide(of: CGSize(width: w, height: h), in: CGSize(width: fw, height: fh), fit: fit)
}
// A library card on an iPhone 13 Pro on its side: 107 x 161 points at 3x.
expect(long(300, 450, 321, 483) == 450, "Steam's 300x450 cover in a library card: its own size (\(long(300, 450, 321, 483)))")
expect(long(600, 900, 321, 483) == 496, "a 600x900 cover in the same card: 496 pixels, not 720 (\(long(600, 900, 321, 483)))")
// Home's hero beside the side card, 460 x 141 points at 3x; a game's page across the screen.
expect(long(1920, 620, 1380, 423) == 1392, "Home's hero: 1392 pixels wide, not 1920 (\(long(1920, 620, 1380, 423)))")
expect(long(1920, 620, 2532, 1170) == 1920, "a hero filling the screen: its own size, never more")
// The logo over the hero, fitted in 230 x 58 points at 3x.
expect(long(640, 360, 690, 174, .fit) == 320, "a 640x360 logo fitted in 230x58 points: 320 pixels (\(long(640, 360, 690, 174, .fit)))")
// The Downloads card's 42 x 63-point thumbnail at 3x.
expect(long(300, 450, 126, 189) == 192, "a cover in the Downloads card: 192 pixels (\(long(300, 450, 126, 189)))")
expect(long(460, 215, 321, 483) == 460, "a wide header in a cover's place (shown whole over a filled copy): its own size")
expect(long(1920, 620, 0, 0) == 1920 && long(0, 0, 300, 300) == 0, "a frame not laid out yet: the picture's own size")
expect(long(300, 450, 321, 483) == long(300, 450, 322, 484), "frames a point apart share one copy")
exit(failed == 0 ? 0 : 1)
'''
if SWIFTC:
    with tempfile.TemporaryDirectory(prefix="bcd-art-") as tmp:
        folder = Path(tmp)
        function = block(art, "static func longSide(of size: CGSize, in pixels: CGSize, fit: BCDArt.Fit) -> Int")
        (folder / "main.swift").write_text(LONGSIDE.replace("FUNCTION", function))
        exe = folder / "longside"
        build = subprocess.run([SWIFTC, "-swift-version", "5", "-o", str(exe), str(folder / "main.swift")],
                               capture_output=True, text=True)
        check(build.returncode == 0, "BCDArtFiles.longSide compiles on the host", build.stderr[-3000:])
        if build.returncode == 0:
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            sys.stdout.write(run.stdout)
            check(run.returncode == 0, "decode sizes: each picture at the size its frame shows", run.stderr[-2000:])

if not SWIFTC:
    print("SKIP: no swiftc for the behaviour checks")
    if args.require_swift:
        check(False, "swiftc is required (--require-swift)")

# ---- build: the preview ------------------------------------------------------------------
if args.skip_preview:
    print("SKIP: the preview build (--skip-preview)")
elif not shutil.which("xcrun"):
    print("SKIP: no xcrun for the preview build")
    if args.require_swift:
        check(False, "xcrun is required for the preview build (--require-swift)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-live-preview-") as tmp:
        run = subprocess.run([sys.executable, str(R / "tools/ui-preview.py"), "--build-only", "--out", tmp],
                             capture_output=True, text=True)
        check(run.returncode == 0, "the preview build compiles (tools/ui-preview.py --build-only)",
              (run.stdout + run.stderr)[-3000:])

print("check-bcd-live:", "FAIL" if failures else "PASS")
sys.exit(1 if failures else 0)
