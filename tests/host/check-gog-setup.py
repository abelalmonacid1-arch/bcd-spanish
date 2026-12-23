#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""GOG's redistributables in BCD (build 632; app/Madeira/BCDGOG/GOGSetup.swift, BCDGOGContent.swift; docs/GOG.md "Redistributables").

A GOG build names redistributables ("openAL", "MSVC2010_x86"); GOG's dependency repository says where each one's files are and which
installer to run. BCD downloads their files into the game's folder with the game (one plan, one journal; the open link serves the
chunks, no sign-in) and runs each installer once per prefix at the game's first start, from the services batch that starts the game.
Only a game BCD installs or repairs from build 632 on has installers to run (its record lists them): a game installed before starts
exactly as it always did. Evidence: The Witcher 2 (GOG) stopped in its Launcher.exe on mfc100u.dll, which the Visual C++ 2010
redistributable the build names would have provided (log HSGX5P, build 622).

Synthetic data only; GOG is never contacted.

  check-gog-setup.py [--require-swift]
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


# ---- the Swift program ----------------------------------------------------------------------
swiftc = os.environ.get("SWIFTC") or shutil.which("swiftc")
if not swiftc:
    print("check-gog-setup: swiftc unavailable; compiled part skipped")
    if args.require_swift:
        failures += 1
else:
    work = Path(tempfile.mkdtemp(prefix="bcd-gog-setup-"))
    try:
        harness = work / "harness.swift"
        shutil.copy(R / "tests/host/gog-setup/bcd_main.swift", harness)
        engine = [str(CONTENT / f) for f in ["BCDContentPlan.swift", "BCDContentCodec.swift", "BCDContentJournal.swift", "BCDContentFetch.swift",
                                              "BCDContentEngine.swift", "BCDContentQueue.swift", "BCDContentSecrets.swift"]]
        files = [str(GOG / f) for f in ["BCDGOGAuth.swift", "BCDGOGCatalog.swift", "BCDGOGContent.swift", "BCDGOGContentV1.swift", "BCDGOGInstall.swift",
                                         "GOGInstallScript.swift", "GOGSetup.swift", "BCDGOGUpdate.swift"]]
        exe = work / "setup"
        build = subprocess.run([swiftc, "-parse-as-library", "-swift-version", "5", "-Onone", "-o", str(exe), str(harness)] + engine + files,
                               capture_output=True, text=True)
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300, env=dict(os.environ, SWIFT_BACKTRACE="enable=no")) if build.returncode == 0 else None
        if run is not None:
            sys.stdout.write("".join("  " + l + "\n" for l in run.stdout.splitlines() if l.startswith(("PASS", "FAIL"))))
        check(run is not None and run.returncode == 0 and "ALL OK" in run.stdout, "BCD's redistributables checks pass",
              (build.stderr[-3000:] if run is None else run.stdout[-1500:] + run.stderr[-800:]))
    finally:
        shutil.rmtree(work, ignore_errors=True)

print(f"check-gog-setup: {failures} FAILED" if failures else "check-gog-setup: all passed")
sys.exit(1 if failures else 0)
