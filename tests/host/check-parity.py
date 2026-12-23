#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Downloads tab's main button: BCDDownloadButton (BCDDownloadsView.swift) compiled alone and run.

  check-parity.py [--require-swift]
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
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + detail) if detail and not cond else ""))
    if not cond:
        failures += 1


def block(text, header):
    """The text from `header` to the brace that closes its first opening brace."""
    p = text.index(header)
    a = text.index("{", p)
    n, b = 1, a + 1
    while n:
        n += (text[b] == "{") - (text[b] == "}")
        b += 1
    return text[p:b]


downloads = (APP / "BCDDownloadsView.swift").read_text()

# ---- behaviour: a download's main button -------------------------------------------------
SWIFTC = os.environ.get("SWIFTC") or shutil.which("swiftc")
TESTS = r'''
var failed = 0
func expect(_ cond: Bool, _ what: String) { print((cond ? "PASS: " : "FAIL: ") + what); if !cond { failed += 1 } }
expect(BCDDownloadButton(paused: false, failed: false) == .pause && !BCDDownloadButton.pause.resumes,
       "a running or waiting download pauses")
expect(BCDDownloadButton(paused: true, failed: false) == .resume && BCDDownloadButton.resume.resumes,
       "a paused download resumes")
expect(BCDDownloadButton(paused: false, failed: true) == .tryAgain && BCDDownloadButton(paused: true, failed: true) == .tryAgain
       && BCDDownloadButton.tryAgain.resumes, "a failed download tries again (it goes on where it stopped)")
exit(failed == 0 ? 0 : 1)
'''
if not SWIFTC:
    print("SKIP: no swiftc for the Downloads checks")
    if args.require_swift:
        check(False, "swiftc is required (--require-swift)")
else:
    pure = block(downloads, "enum BCDDownloadButton: Equatable")
    with tempfile.TemporaryDirectory(prefix="bcd-parity-") as tmp:
        folder = Path(tmp)
        (folder / "main.swift").write_text("import Foundation\n" + pure + "\n" + TESTS)
        exe = folder / "check"
        build = subprocess.run([SWIFTC, "-swift-version", "5", "-o", str(exe), str(folder / "main.swift")],
                               capture_output=True, text=True)
        check(build.returncode == 0, "BCDDownloadButton compiles alone on the host", build.stderr[-3000:])
        if build.returncode == 0:
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            sys.stdout.write(run.stdout)
            check(run.returncode == 0, "Downloads: the main button", run.stderr[-2000:])

print("check-parity:", "FAIL" if failures else "PASS")
sys.exit(1 if failures else 0)
