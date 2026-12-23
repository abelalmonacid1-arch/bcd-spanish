#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""GOG's owned DLC, updates and repair in BCD (build 632; app/Madeira/BCDGOG/BCDGOGUpdate.swift, BCDGOGContent.swift, BCDGOG.swift).

DLC the account owns installs with the game (its depots, in the game's language, its chunks served by its own product). An installed game's
page offers Update when GOG has a newer build or owned DLC the game lacks (found when the page opens), and Repair. An update plans only the
files that changed (the installed build's file lists against the new build's: the disk is not read), a repair reads every installed file
and compares it chunk by chunk with the build; the files download into the usual staging folder and go into the game's folder one rename
each, after the files the new build no longer has are removed. Nothing starts by itself: Update and Repair are buttons.

Synthetic data only; GOG is never contacted.

  check-gog-update.py [--require-swift]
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
GOG = APP / "BCDGOG"
CONTENT = APP / "BCDContent"
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)) if detail and not cond else ""))
    if not cond:
        failures += 1


swiftc = os.environ.get("SWIFTC") or shutil.which("swiftc")
if not swiftc:
    print("check-gog-update: swiftc unavailable; compiled part skipped")
    if args.require_swift:
        failures += 1
else:
    work = Path(tempfile.mkdtemp(prefix="bcd-gog-update-"))
    try:
        main = work / "main.swift"
        shutil.copy(R / "tests/host/gog-update/bcd_main.swift", main)
        engine = [str(CONTENT / f) for f in ["BCDContentPlan.swift", "BCDContentCodec.swift", "BCDContentJournal.swift", "BCDContentFetch.swift",
                                              "BCDContentEngine.swift", "BCDContentQueue.swift", "BCDContentSecrets.swift"]]
        files = [str(GOG / f) for f in ["BCDGOGAuth.swift", "BCDGOGCatalog.swift", "BCDGOGContent.swift", "BCDGOGContentV1.swift", "BCDGOGInstall.swift",
                                         "GOGInstallScript.swift", "GOGSetup.swift", "BCDGOGUpdate.swift"]]
        exe = work / "update"
        build = subprocess.run([swiftc, "-swift-version", "5", "-Onone", "-o", str(exe), str(main)] + engine + files, capture_output=True, text=True)
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300, env=dict(os.environ, SWIFT_BACKTRACE="enable=no")) if build.returncode == 0 else None
        if run is not None:
            sys.stdout.write("".join("  " + l + "\n" for l in run.stdout.splitlines() if l.startswith(("PASS", "FAIL"))))
        check(run is not None and run.returncode == 0 and "ALL OK" in run.stdout, "BCD's DLC, update and repair checks pass",
              (build.stderr[-3000:] if run is None else run.stdout[-1500:] + run.stderr[-800:]))
    finally:
        shutil.rmtree(work, ignore_errors=True)

print(f"check-gog-update: {failures} FAILED" if failures else "check-gog-update: all passed")
sys.exit(1 if failures else 0)
