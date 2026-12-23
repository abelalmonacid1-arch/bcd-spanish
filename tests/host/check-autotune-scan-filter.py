#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The log scanner's pair filter (build 657; app/Madeira/AutoTuneCore.swift, AutoTuneLogScanner).

Auto-tune reads the last session's log when the next one starts: every line against every signal of every rule (about 1,600
signals, each a memmem). The Last of Us Part I's logs of build 656 were 17 to 51 MB (up to 357,000 lines), and the scan ran for
about two minutes at 70 to 100 % of an efficiency core while the game was starting and loading ("[xp-names] ... uses 100% of a
core; its stack ... memmem <- AutoTuneLogScanner.find <- hasAll <- line <- feed <- scan <- AutoTune.analyse", five of six logs).
A needle can only be in a line when every pair of neighbouring bytes of the needle is in the line; the scanner now notes each
line's pairs once (4096 hashed bits) and searches a signal only when the pairs of all its needles are there.
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:2000])


swiftc = shutil.which("swiftc")
logs = sorted((R / "tests/fixtures/autotune").glob("*.log"))
if swiftc:
    with tempfile.TemporaryDirectory(prefix="scanfilter-") as tmp:
        exe = str(pathlib.Path(tmp) / "scanfilter")
        b = subprocess.run([swiftc, "-O", "-parse-as-library", "-swift-version", "5", "-o", exe,
                            str(R / "app/Madeira/AutoTuneCore.swift"), str(R / "app/Madeira/AutoTuneRules.generated.swift"),
                            str(R / "tests/host/autotune_scan_filter.swift")], capture_output=True, text=True)
        check("the scanner and the comparison build on the host", b.returncode == 0, b.stderr[-3000:])
        if b.returncode == 0:
            r = subprocess.run([exe] + [str(p) for p in logs], capture_output=True, text=True)
            print(r.stdout.strip()[-1500:])
            check("%d fixture logs and the made-up lines: the filter changes no count, first line, evidence or line count" % len(logs),
                  r.returncode == 0 and "all equal" in r.stdout and len(logs) > 500, r.stdout[-2000:] + r.stderr[-1000:])
else:
    print("note: no swiftc on this host; the comparison was not run")


print("PASS: autotune-scan-filter" if ok else "FAILED: autotune-scan-filter")
sys.exit(0 if ok else 1)
