#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Epic's cloud saves in BCD (build 632; app/Madeira/BCDEpic/EpicFormats.swift, EpicCloudSaves.swift, BCDEpicCloudCore.swift, BCDEpicCloud.swift).

A cloud save is a snapshot (a manifest and the 1 MiB chunks it names) in the account's savesync folder for the game; an upload is a new snapshot and
Epic's older ones stay. The formats and the sync decision are upstream Madeira's two files (Legendary-derived); the transport, the record store, the
page's state and the sync's steps are BCD's. It is OFF until the player turns it on for a game (it writes to the player's Epic account): nothing is read
from or sent to Epic's save service before that.

Synthetic data only; Epic is never contacted.

  check-epic-cloud.py [--require-swift]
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
EPIC = APP / "BCDEpic"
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
    print("check-epic-cloud: swiftc unavailable; compiled part skipped")
    if args.require_swift:
        failures += 1
else:
    work = Path(tempfile.mkdtemp(prefix="bcd-epic-cloud-"))
    try:
        # upstream's driver: its self-test, then a Swift pack and a Swift fetch through a directory standing in for the service
        driver_exe = work / "driver"
        build = subprocess.run([swiftc, "-O", "-swift-version", "5", "-o", str(driver_exe), str(R / "tests/host/epic-cloud/main.swift"),
                                str(EPIC / "EpicFormats.swift"), str(EPIC / "EpicCloudSaves.swift")], capture_output=True, text=True)
        selftest = subprocess.run([str(driver_exe), "selftest"], capture_output=True, text=True) if build.returncode == 0 else None
        check(selftest is not None and selftest.returncode == 0 and "ALL OK" in selftest.stdout, "upstream's self-test passes on the two files (decision table, filters, save folders, chunks)",
              build.stderr[-2000:] if selftest is None else selftest.stdout[-1000:])
        if selftest is not None:
            src, cloud, dest, backup = work / "device", work / "cloud", work / "restored", work / "backup"
            (src / "Profiles").mkdir(parents=True)
            (src / "slot1.sav").write_bytes(os.urandom(5000))
            (src / "Profiles/big.dat").write_bytes(os.urandom(2_300_000))
            (src / "empty.bin").write_bytes(b"")
            pack = subprocess.run([str(driver_exe), "pack", str(src), str(cloud), "TestApp", "0123456789abcdef0123456789abcdef", "{AppData}/Test/Saved", "2026.10.15-12.30.45"],
                                  capture_output=True, text=True)
            fetch = subprocess.run([str(driver_exe), "fetch", str(cloud), str(dest), str(backup), "TestApp", "0123456789abcdef0123456789abcdef"], capture_output=True, text=True)
            same = all((dest / rel).read_bytes() == (src / rel).read_bytes() for rel in ("slot1.sav", "Profiles/big.dat", "empty.bin")) if fetch.returncode == 0 else False
            check(pack.returncode == 0 and fetch.returncode == 0 and same, "a snapshot packed by the Swift writer is restored by the Swift reader, byte for byte", pack.stderr[-500:] + fetch.stderr[-500:])
        # BCD's
        harness = work / "harness.swift"
        shutil.copy(R / "tests/host/epic-cloud/bcd_main.swift", harness)
        engine = [str(CONTENT / f) for f in ["BCDContentPlan.swift", "BCDContentCodec.swift", "BCDContentJournal.swift", "BCDContentFetch.swift",
                                              "BCDContentEngine.swift", "BCDContentQueue.swift", "BCDContentSecrets.swift"]]
        epic = [str(EPIC / f) for f in ["BCDEpicLog.swift", "BCDEpicAuth.swift", "BCDEpicSession.swift", "BCDEpicCatalog.swift", "EpicFormats.swift",
                                         "EpicCloudSaves.swift", "BCDEpicCloudCore.swift"]]
        exe = work / "bcd-cloud-test"
        build = subprocess.run([swiftc, "-parse-as-library", "-swift-version", "5", "-Onone", "-o", str(exe), str(harness)] + engine + epic, capture_output=True, text=True)
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300, env=dict(os.environ, SWIFT_BACKTRACE="enable=no")) if build.returncode == 0 else None
        if run is not None:
            sys.stdout.write("".join("  " + l + "\n" for l in run.stdout.splitlines() if l.startswith(("PASS", "FAIL"))))
        check(run is not None and run.returncode == 0 and "ALL OK" in run.stdout, "BCD's Epic cloud checks pass",
              (build.stderr[-3000:] if run is None else run.stdout[-1500:] + run.stderr[-800:]))
    finally:
        shutil.rmtree(work, ignore_errors=True)

print(f"check-epic-cloud: {failures} FAILED" if failures else "check-epic-cloud: all passed")
sys.exit(1 if failures else 0)
