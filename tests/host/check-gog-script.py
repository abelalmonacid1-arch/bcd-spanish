#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""GOG's install script in BCD (build 632; app/Madeira/BCDGOG/GOGInstallScript.swift, BCDGOGRegistry.swift; docs/GOG.md "Install script").

GOG Galaxy runs a build's goggame-<id>.script after an install; its setRegistry values are what a game or its launcher reads to
find itself (The Witcher: Enhanced Edition's launcher quits after half a second without InstallFolder). BCD keeps the script
with the install and writes the values into the prefix before each start of a game it installed or repaired with the script in
mind. A game installed before starts exactly as it did (the record has no mark), unless env.BCD_GOG_SCRIPT = 1 asks.

Synthetic data only; GOG is never contacted.

  check-gog-script.py [--require-swift]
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


# ---- the Swift programs ---------------------------------------------------------------------
swiftc = os.environ.get("SWIFTC") or shutil.which("swiftc")
if not swiftc:
    print("check-gog-script: swiftc unavailable; compiled part skipped")
    if args.require_swift:
        failures += 1
else:
    work = Path(tempfile.mkdtemp(prefix="bcd-gog-script-"))
    try:
        theirs = work / "theirs"
        build = subprocess.run([swiftc, str(GOG / "GOGInstallScript.swift"), str(R / "tests/host/gog-script/main.swift"), "-o", str(theirs)],
                               capture_output=True, text=True)
        run = subprocess.run([str(theirs)], capture_output=True, text=True) if build.returncode == 0 else None
        if run is not None:
            sys.stdout.write("".join("  " + l + "\n" for l in run.stdout.splitlines() if l.startswith(("PASS", "FAIL"))))
        check(run is not None and "ALL OK" in run.stdout, "upstream's GOGInstallScript test passes on the file as it came",
              (build.stderr[-3000:] if run is None else run.stdout[-1500:]))
        main = work / "main.swift"
        shutil.copy(R / "tests/host/gog-script/bcd_main.swift", main)
        engine = [str(CONTENT / f) for f in ["BCDContentPlan.swift", "BCDContentCodec.swift", "BCDContentJournal.swift", "BCDContentFetch.swift",
                                              "BCDContentEngine.swift", "BCDContentQueue.swift", "BCDContentSecrets.swift"]]
        files = [str(GOG / f) for f in ["BCDGOGAuth.swift", "BCDGOGCatalog.swift", "BCDGOGContent.swift", "BCDGOGContentV1.swift", "BCDGOGInstall.swift",
                                         "GOGInstallScript.swift", "GOGSetup.swift", "BCDGOGUpdate.swift", "BCDGOGRegistry.swift"]]
        ours = work / "ours"
        build = subprocess.run([swiftc, "-swift-version", "5", "-Onone", "-o", str(ours), str(main)] + engine + files, capture_output=True, text=True)
        run = subprocess.run([str(ours)], capture_output=True, text=True, timeout=300, env=dict(os.environ, SWIFT_BACKTRACE="enable=no")) if build.returncode == 0 else None
        if run is not None:
            sys.stdout.write("".join("  " + l + "\n" for l in run.stdout.splitlines() if l.startswith(("PASS", "FAIL"))))
        check(run is not None and run.returncode == 0 and "ALL OK" in run.stdout, "BCD's registry writer and support-file checks pass",
              (build.stderr[-3000:] if run is None else run.stdout[-1500:] + run.stderr[-800:]))
    finally:
        shutil.rmtree(work, ignore_errors=True)

print(f"check-gog-script: {failures} FAILED" if failures else "check-gog-script: all passed")
sys.exit(1 if failures else 0)
