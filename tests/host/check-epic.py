#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Epic Games in BCD (app/Madeira/BCDEpic/): milestone 0, sign-in and the owned games; milestone 1, install and play.

Never contacts Epic and holds no account data: Epic's replies are synthetic, written in
tests/host/epic_checks.swift (milestone 0) and tests/host/epic_fixtures.py with
tests/host/epic_install_checks.swift (milestone 1: builds, manifests, chunk files and a local CDN written by
the test), and Epic's hosts are stand-ins (a stub transport, a URLProtocol for the real URLSession transport,
a local server for the CDN). Every name, code and token in the fixtures is made up.

  check-epic.py [--require-swift] [--require-preview]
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
EPIC = APP / "BCDEpic"
CONTENT = APP / "BCDContent"
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
ap.add_argument("--require-preview", action="store_true", help="accepted, has no effect")
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)) if detail and not cond else ""))
    if not cond:
        failures += 1


M2_HOST_FILES = ["BCDEpicSigned.swift", "BCDEpicCredentials.swift", "BCDEpicHostFiles.swift"]
HOST_FILES = ["BCDEpicLog.swift", "BCDEpicAuth.swift", "BCDEpicSession.swift", "BCDEpicCatalog.swift"]
INSTALL_HOST_FILES = HOST_FILES + ["BCDEpicManifest.swift", "BCDEpicRules.swift", "BCDEpicContent.swift", "BCDEpicInstall.swift"]
LAUNCH_HOST_FILES = INSTALL_HOST_FILES + M2_HOST_FILES
CONTENT_HOST_FILES = ["BCDContentPlan.swift", "BCDContentCodec.swift", "BCDContentJournal.swift", "BCDContentFetch.swift",
                      "BCDContentEngine.swift", "BCDContentQueue.swift", "BCDContentSecrets.swift"]

# ---- the Swift harness ---------------------------------------------------------------------
swiftc = shutil.which("swiftc")
if not swiftc:
    check(not args.require_swift, "Swift compiler available")
else:
    work = Path(tempfile.mkdtemp(prefix="bcd-epic-"))
    try:
        exe = work / "harness"
        build = subprocess.run([swiftc, "-parse-as-library", "-swift-version", "5", "-Onone", "-o", str(exe), str(R / "tests/host/epic_checks.swift")]
                               + [str(CONTENT / f) for f in CONTENT_HOST_FILES] + [str(EPIC / f) for f in HOST_FILES],
                               capture_output=True, text=True)
        check(build.returncode == 0, "the production Epic and engine files compile on the host", build.stderr[-4000:])
        if build.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=600, env=dict(os.environ, SWIFT_BACKTRACE="enable=no"))
            lines = [l for l in r.stdout.splitlines() if not l.startswith("LOG ")]
            passed = sum(1 for l in lines if l.startswith("PASS"))
            for l in lines:
                if l.startswith("FAIL"):
                    print("  " + l)
            check(r.returncode == 0 and passed >= 150 and lines and lines[-1] == "EPIC-HARNESS: all passed",
                  f"the Swift harness passed ({passed} checks)", ((r.stderr or "")[-2000:] + "\n".join(lines[-6:])).strip())
        # Milestone 1: the install harness, over synthetic builds on a local CDN.
        sys.path.insert(0, str(R / "tests/host"))
        import epic_fixtures
        install_exe = work / "install-harness"
        sanitize = ["-sanitize=address"] if os.environ.get("BCD_EPIC_ASAN", "1") == "1" else []
        build = subprocess.run([swiftc, "-parse-as-library", "-swift-version", "5", "-Onone"] + sanitize + ["-o", str(install_exe), str(R / "tests/host/epic_install_checks.swift")]
                               + [str(CONTENT / f) for f in CONTENT_HOST_FILES] + [str(EPIC / f) for f in INSTALL_HOST_FILES],
                               capture_output=True, text=True)
        if build.returncode != 0 and sanitize:
            sanitize = []
            build = subprocess.run([swiftc, "-parse-as-library", "-swift-version", "5", "-Onone", "-o", str(install_exe), str(R / "tests/host/epic_install_checks.swift")]
                                   + [str(CONTENT / f) for f in CONTENT_HOST_FILES] + [str(EPIC / f) for f in INSTALL_HOST_FILES],
                                   capture_output=True, text=True)
        check(build.returncode == 0, "the install harness compiles against the production files" + (" (with AddressSanitizer)" if sanitize else ""), build.stderr[-6000:])
        if build.returncode == 0:
            cdn = epic_fixtures.Cdn()
            cdn.start()
            try:
                import json
                fx_dir = work / "fixture"
                fx_dir.mkdir()
                fixture = epic_fixtures.write_fixtures(str(fx_dir), cdn)
                (work / "fixture.json").write_text(json.dumps(fixture))
                r = subprocess.run([str(install_exe)], capture_output=True, text=True, timeout=900,
                                   env=dict(os.environ, SWIFT_BACKTRACE="enable=no", EPIC_FIXTURE=str(work / "fixture.json")))
            finally:
                cdn.stop()
            lines = [l for l in r.stdout.splitlines() if not l.startswith("LOG ")]
            passed = sum(1 for l in lines if l.startswith("PASS"))
            for l in lines:
                if l.startswith("FAIL"):
                    print("  " + l)
            check(r.returncode == 0 and passed >= 240 and lines and lines[-1] == "EPIC-INSTALL-HARNESS: all passed",
                  f"the install harness passed ({passed} checks)", ((r.stderr or "")[-3000:] + "\n".join(lines[-8:])).strip())
        # Milestone 2: the launch harness, and BCD Host's own reader on the request files it writes.
        launch_exe = work / "launch-harness"
        build = subprocess.run([swiftc, "-parse-as-library", "-swift-version", "5", "-Onone"] + sanitize + ["-o", str(launch_exe), str(R / "tests/host/epic_launch_checks.swift")]
                               + [str(CONTENT / f) for f in CONTENT_HOST_FILES] + [str(EPIC / f) for f in LAUNCH_HOST_FILES], capture_output=True, text=True)
        check(build.returncode == 0, "the launch harness compiles against the production files" + (" (with AddressSanitizer)" if sanitize else ""), build.stderr[-6000:])
        if build.returncode == 0:
            out = work / "requests"
            out.mkdir()
            r = subprocess.run([str(launch_exe)], capture_output=True, text=True, timeout=600, env=dict(os.environ, SWIFT_BACKTRACE="enable=no", EPIC_LAUNCH_OUT=str(out)))
            lines = [l for l in r.stdout.splitlines() if not l.startswith("LOG ")]
            passed = sum(1 for l in lines if l.startswith("PASS"))
            for l in lines:
                if l.startswith("FAIL"):
                    print("  " + l)
            check(r.returncode == 0 and passed >= 120 and lines and lines[-1] == "EPIC-LAUNCH-HARNESS: all passed",
                  f"the launch harness passed ({passed} checks)", ((r.stderr or "")[-3000:] + "\n".join(lines[-8:])).strip())
            cc = shutil.which(os.environ.get("CC_HOST", "cc"))
            if cc and (out / "samples.json").exists():
                import json
                reader = work / "parse-file"
                built = subprocess.run([cc, "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(R / "bcd-host/src"), "-o", str(reader),
                                        str(R / "bcd-host/tests/parse_file.c"), str(R / "bcd-host/src/request.c")], capture_output=True, text=True)
                check(built.returncode == 0, "bcd-host's own reader (request.c) builds for the cross-check", built.stderr[-2000:])
                if built.returncode == 0:
                    samples = json.loads((out / "samples.json").read_text())
                    for sample in samples:
                        got = subprocess.run([str(reader), str(out / (sample["name"] + ".req"))], capture_output=True, text=True).stdout
                        fields = dict(l.split("=", 1) for l in got.splitlines() if "=" in l)
                        if sample["parses"]:
                            program = sample["program"]
                            folder = sample["cwd"] or (program.rsplit("\\", 1)[0] if program.count("\\") > 1 else program[:3])
                            cmdline = '"' + program + '"' + (" " + sample["arguments"] if sample["arguments"] else "")
                            check(fields.get("flags") == str(sample["flags"]) and fields.get("program") == program and fields.get("cwd") == folder
                                  and fields.get("cmdline") == cmdline and fields.get("ovt") == sample["ovt"],
                                  f"the C reader understands the Swift writer's {sample['name']!r} request exactly", got[:600])
                        else:
                            check(re.fullmatch(r"error=\d+", got.strip()) is not None, f"the C reader refuses the {sample['name']!r} request the writer made on purpose", got[:200])
    finally:
        shutil.rmtree(work, ignore_errors=True)

print(f"check-epic: {failures} FAILED" if failures else "check-epic: all passed")
sys.exit(1 if failures else 0)
