#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Paulo Eduardo Correa (pauloec): the native iPhone Duo interface (Liquid Glass, system tabs, controller navigation, Windows desktop on Home), from thebcd69/bcd-games pull request #43; GPL-3.0-only, modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
# Modified by BCD on 2026-12-03 to protect touch selection in the expanded system sidebar.
"""Experimental support for the foldable iPhone, iPhone Duo (BCDFoldable.swift, BCDFoldableLive.swift, BCDFoldableSettings.swift).

Owner's rule (2026-10-25): nothing that works today may change. Every new behaviour runs only on the foldable model (its
model identifier) AND with an experimental switch on; the switch is off by default, also on that model, because nothing here
could be run on the device (Xcode 26.3 has no simulator of it) and the identifier comes from secondary sources.
"""
import argparse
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
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-3000:]) if detail and not cond else ""))
    ok = ok and bool(cond)


# ---------------------------------------------------------------- Swift
xcrun = shutil.which("xcrun")
if not xcrun:
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-foldable-") as t:
        t = Path(t)
        (t / "Main.swift").write_text((Path(__file__).resolve().parent / "bcd_foldable_checks.swift").read_text())
        r = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(t / "run"), str(t / "Main.swift"),
                            str(APP / "BCDFoldable.swift"), str(APP / "GuestDisplay.swift")], capture_output=True, text=True)
        check("the gate, the display shape and the tracker compile on the host", r.returncode == 0, r.stderr)
        if r.returncode == 0:
            r = subprocess.run([str(t / "run")], capture_output=True, text=True)
            print(r.stdout, end="")
            check("the gate, the display shape and the tracker behave", r.returncode == 0, r.stdout + r.stderr)

sys.exit(0 if ok else 1)
