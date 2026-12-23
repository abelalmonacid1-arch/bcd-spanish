#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""What a session leaves behind (round 603): the [session] summary line, and the one question after a session that closed unexpectedly.

Behaviour (swiftc; --require-swift makes its absence a failure):
  - app/Madeira/BCDSessionCore.swift compiled with tests/host/bcd_session_checks.swift: the summary line (average, 1% and 0.1% lows from
    the 99th and 99.9th percentile frames, the worst frame, stalls kept apart, the peak, the heat reached, the API), reading it back,
    the marker rules (one question per marker, in front or in the background, never for an old or future marker, never when turned off),
    and the screenshot's rules (size, file name, which log a picture belongs to);
  - the line the app writes is read by the replay's scanner (AutoTuneCore.swift: whole numbers; nothing decides by them).

  check-bcd-session-record.py [--require-swift]
"""
import argparse
import json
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
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)) if detail and not cond else ""))
    if not cond:
        failures += 1


# ---- behaviour --------------------------------------------------------------------------------------------------
swiftc = shutil.which("swiftc")
if not swiftc:
    check(not args.require_swift, "swiftc on the host (behaviour checks)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-session-") as t:
        t = Path(t)
        exe = t / "run"
        b = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(exe), str(APP / "BCDSessionCore.swift"),
                            str(R / "tests/host/bcd_session_checks.swift")], capture_output=True, text=True)
        check(b.returncode == 0, "the session core and its checks compile on the host", b.stderr[-1500:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            oks = [l for l in r.stdout.splitlines() if l.startswith("ok")]
            bad = [l for l in r.stdout.splitlines() if l.startswith("FAIL") or l.startswith("     ")]
            check(r.returncode == 0 and oks, f"the session rules: {len(oks)} checks", "\n      ".join(bad[:12]))

        log = [
            "[bcd] library launch Hollow Knight: x",
            "[session] length=300s partial=1 play=250s frames=15000 avg=60.0 low1=50.0 worst=40ms stalls=0/0s peak=2000MB limit=5800MB thermal=nominal lpm=0 game=Hollow Knight",
            "[session] length=1234s play=1180s frames=71234 avg=58.7 low1=41.2 low01=22.5 worst=215ms stalls=2/14s peak=3412MB limit=5800MB thermal=fair lpm=0 api=D3D11/64 game=Hollow Knight",
            "[session] the last session of Old Game did not end cleanly (in front); asking whether to send its log",
            "[screenshot] saved Hollow Knight 2026-10-25 21.05.03.jpg 1864x860 412 KB photos=asked black=0",
        ]

        # the replay's scanner
        replay = t / "replay"
        b = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(replay), str(APP / "AutoTuneCore.swift"),
                            str(APP / "AutoTuneRules.generated.swift"), str(R / "tests/host/autotune_replay.swift")], capture_output=True, text=True)
        check(b.returncode == 0, "the replay tool builds with the scanner", b.stderr[-800:])
        if b.returncode == 0:
            for name, lines, want in (("whole", log[2:3], (58, 41, 1180, False)), ("partial only", log[1:2], (60, 50, 250, True)),
                                      ("both: the newest wins", log[1:3], (58, 41, 1180, False)),
                                      ("none", [log[3], log[4]], (None, None, None, False))):
                f = t / (name.split()[0] + ".txt")
                f.write_text("[build] v0.1.603 (603)\n" + "\n".join(lines) + "\n")
                r = subprocess.run([str(replay), str(f)], capture_output=True, text=True)
                try:
                    j = json.loads(r.stdout.splitlines()[-1])["facts"]
                    got = (j.get("sessionAverageFPS"), j.get("sessionLow1FPS"), j.get("sessionPlaySeconds"), j.get("sessionPartial", False))
                except (IndexError, ValueError, KeyError):
                    got = None
                check(got == want, f"the replay's scanner reads the summary ({name}): average, 1% low, seconds played, partial", f"{got} want {want} {r.stderr[-200:]}")

print("check-bcd-session-record: " + ("PASS" if failures == 0 else f"{failures} FAILED"))
sys.exit(0 if failures == 0 else 1)
