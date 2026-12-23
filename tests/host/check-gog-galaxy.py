#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""GOG Galaxy features in BCD (build 660; app/Madeira/BCDGOG/Galaxy/; docs/GOG.md "Galaxy").

A GOG game's Galaxy SDK asks GOG's own client, on 127.0.0.1:9977, for the game's sign-in, achievements, statistics and leaderboards.
With the game's switch on (env.BCD_GOG_GALAXY = 1; off by default) BCD answers there while the game runs. The service is the Playport
authors' (GalaxyWire, GalaxyService, GalaxyListener), as upstream Madeira's branch playport/gog carries it; the token source, the game's
identity and the listener's life are BCD's, on BCD's own GOG sign-in.

Synthetic data only; GOG is never contacted.

  check-gog-galaxy.py [--require-swift]
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
GOG = APP / "BCDGOG"
GALAXY = GOG / "Galaxy"   # the six files of this feature, in a folder of their own
CONTENT = APP / "BCDContent"
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)[:1500]) if detail and not cond else ""))
    if not cond:
        failures += 1


# ---------------------------------------------------------------- behaviour
swiftc = os.environ.get("SWIFTC") or shutil.which("swiftc")
if not swiftc:
    print("check-gog-galaxy: swiftc unavailable; compiled part skipped")
    if args.require_swift:
        failures += 1
else:
    tests = (R / "tests/host/gog-galaxy/GalaxyTests.swift").read_text()
    methods = re.findall(r"^    func (test\w+)\(\) (async )?(throws )?\{", tests, re.M)
    check(len(methods) == 15 and len(methods) == len(re.findall(r"^    func test", tests, re.M)), "Playport's 15 Galaxy tests are all found", methods)
    run = ["let playport = GalaxyTests()"]
    for name, is_async, throws in methods:
        call = ("try " if throws else "") + ("await " if is_async else "") + f"playport.{name}()"
        run.append(f'do {{ {call}; ran += 1 }} catch {{ fail("{name} threw \\(error)") }}' if throws else f"{call}; ran += 1")
    run.append(f'expect(ran == {len(methods)}, "every Playport test ran")')
    run.append('if failures == 0 { print("PASS: Playport\'s Galaxy tests (wire, service, socket) on BCD\'s copy; BCD\'s identity, kept file, manifest link, token grant and log") }')
    run.append("exit(failures == 0 ? 0 : 1)")
    with tempfile.TemporaryDirectory(prefix="bcd-gog-galaxy-") as tmp:
        work = Path(tmp)
        main = work / "main.swift"
        main.write_text((R / "tests/host/gog-galaxy/bcd_main.swift").read_text() + "var ran = 0\n" + "\n".join(run) + "\n")
        engine = [str(CONTENT / f) for f in ["BCDContentPlan.swift", "BCDContentCodec.swift", "BCDContentJournal.swift", "BCDContentFetch.swift",
                                              "BCDContentEngine.swift", "BCDContentQueue.swift", "BCDContentSecrets.swift"]]
        files = [str(GOG / f) for f in ["BCDGOGAuth.swift", "BCDGOGCatalog.swift", "BCDGOGContent.swift", "BCDGOGContentV1.swift", "BCDGOGInstall.swift",
                                         "GOGInstallScript.swift", "GOGSetup.swift", "BCDGOGUpdate.swift"]]
        files += [str(GALAXY / f) for f in ["GalaxyWire.swift", "GalaxyService.swift", "GalaxyListener.swift", "BCDGOGGalaxyCore.swift"]]
        extra = [str(R / "tests/host/gog-galaxy/xct.swift"), str(R / "tests/host/gog-galaxy/GalaxyTests.swift")]
        exe = work / "check"
        build = subprocess.run([swiftc, "-swift-version", "5", "-Onone", "-o", str(exe), str(main)] + engine + files + extra, capture_output=True, text=True)
        check(build.returncode == 0, "BCD's copy of the Galaxy files compiles on the host with BCD's GOG code and Playport's tests", build.stderr[-3000:])
        if build.returncode == 0:
            ran = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            print(ran.stdout.rstrip())
            check(ran.returncode == 0, "the Galaxy checks pass", (ran.stdout + ran.stderr)[-3000:])

print("FAIL" if failures else "PASS")
sys.exit(1 if failures else 0)
