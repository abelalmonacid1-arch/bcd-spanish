#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A Steam game's version, its beta branches (app/Madeira/BCDGameVersion.swift, BCDSteamBranches/; docs/STEAM_LIBRARY.md, "Version").

Never contacts Steam. Compiles the section's rules (BCDGameVersion.swift) with the page's rules and runs them on synthetic states,
then compiles the install record writer (AppManifestWriter.swift) and compares its records with fixed ones, for a public install and
a beta. (The engine half is run by tests/host/check-steam-library.py: the branch list, the private section, a whole beta install
and the switch back through a local content server.)
Run with python3; --require-swift fails when xcrun swiftc is missing (the macOS build runner).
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
    print(("ok   " if cond else "FAIL ") + what + ("" if cond or not detail else "\n     " + str(detail)))
    ok &= bool(cond)


def read(path):
    return Path(path).read_text(encoding="utf-8")


# The install record before version selection existed (written by the writer of that day, from the same arguments), and the same with a beta.
RECORD_PUBLIC = (
    '"AppState"\n'
    '{\n'
    '\t"appid"\t\t"9000"\n'
    '\t"universe"\t\t"1"\n'
    '\t"name"\t\t"Fixture Game"\n'
    '\t"StateFlags"\t\t"4"\n'
    '\t"installdir"\t\t"Fixture Game"\n'
    '\t"LastUpdated"\n'
    '\t"LastPlayed"\t\t"0"\n'
    '\t"SizeOnDisk"\t\t"1234"\n'
    '\t"StagingSize"\t\t"0"\n'
    '\t"buildid"\t\t"1000"\n'
    '\t"LastOwner"\t\t"76561190000000000"\n'
    '\t"DownloadType"\t\t"1"\n'
    '\t"UpdateResult"\t\t"0"\n'
    '\t"BytesToDownload"\t\t"0"\n'
    '\t"BytesDownloaded"\t\t"0"\n'
    '\t"BytesToStage"\t\t"0"\n'
    '\t"BytesStaged"\t\t"0"\n'
    '\t"TargetBuildID"\t\t"1000"\n'
    '\t"AutoUpdateBehavior"\t\t"0"\n'
    '\t"AllowOtherDownloadsWhileRunning"\t\t"0"\n'
    '\t"ScheduledAutoUpdate"\t\t"0"\n'
    '\t"InstalledDepots"\n'
    '\t{\n'
    '\t\t"9001"\n'
    '\t\t{\n'
    '\t\t\t"manifest"\t\t"111"\n'
    '\t\t\t"size"\t\t"1000"\n'
    '\t\t}\n'
    '\t\t"9002"\n'
    '\t\t{\n'
    '\t\t\t"manifest"\t\t"112"\n'
    '\t\t\t"size"\t\t"234"\n'
    '\t\t}\n'
    '\t}\n'
    '\t"SharedDepots"\n'
    '\t{\n'
    '\t\t"9003"\t\t"9100"\n'
    '\t}\n'
    '\t"CheckGuid"\n'
    '\t{\n'
    '\t\t"0"\t\t"tool\\\\custom.bin"\n'
    '\t}\n'
    '\t"UserConfig"\n'
    '\t{\n'
    '\t\t"language"\t\t"german"\n'
    '\t}\n'
    '\t"MountedConfig"\n'
    '\t{\n'
    '\t\t"language"\t\t"german"\n'
    '\t}\n'
    '}'
)
RECORD_BETA = (
    '"AppState"\n'
    '{\n'
    '\t"appid"\t\t"9000"\n'
    '\t"universe"\t\t"1"\n'
    '\t"name"\t\t"Fixture Game"\n'
    '\t"StateFlags"\t\t"4"\n'
    '\t"installdir"\t\t"Fixture Game"\n'
    '\t"LastUpdated"\n'
    '\t"LastPlayed"\t\t"0"\n'
    '\t"SizeOnDisk"\t\t"1234"\n'
    '\t"StagingSize"\t\t"0"\n'
    '\t"buildid"\t\t"1000"\n'
    '\t"LastOwner"\t\t"76561190000000000"\n'
    '\t"DownloadType"\t\t"1"\n'
    '\t"UpdateResult"\t\t"0"\n'
    '\t"BytesToDownload"\t\t"0"\n'
    '\t"BytesDownloaded"\t\t"0"\n'
    '\t"BytesToStage"\t\t"0"\n'
    '\t"BytesStaged"\t\t"0"\n'
    '\t"TargetBuildID"\t\t"1000"\n'
    '\t"AutoUpdateBehavior"\t\t"0"\n'
    '\t"AllowOtherDownloadsWhileRunning"\t\t"0"\n'
    '\t"ScheduledAutoUpdate"\t\t"0"\n'
    '\t"InstalledDepots"\n'
    '\t{\n'
    '\t\t"9001"\n'
    '\t\t{\n'
    '\t\t\t"manifest"\t\t"111"\n'
    '\t\t\t"size"\t\t"1000"\n'
    '\t\t}\n'
    '\t\t"9002"\n'
    '\t\t{\n'
    '\t\t\t"manifest"\t\t"112"\n'
    '\t\t\t"size"\t\t"234"\n'
    '\t\t}\n'
    '\t}\n'
    '\t"SharedDepots"\n'
    '\t{\n'
    '\t\t"9003"\t\t"9100"\n'
    '\t}\n'
    '\t"CheckGuid"\n'
    '\t{\n'
    '\t\t"0"\t\t"tool\\\\custom.bin"\n'
    '\t}\n'
    '\t"UserConfig"\n'
    '\t{\n'
    '\t\t"language"\t\t"german"\n'
    '\t\t"BetaKey"\t\t"preview"\n'
    '\t}\n'
    '\t"MountedConfig"\n'
    '\t{\n'
    '\t\t"language"\t\t"german"\n'
    '\t\t"BetaKey"\t\t"preview"\n'
    '\t}\n'
    '}'
)


# ------------------------------------------------------------------------------ The section, compiled
page_rules = read(APP / "BCDGameVersion.swift")
page = read(APP / "BCDGamePage.swift")
if not shutil.which("xcrun"):
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    start = page.index("// MARK: - The page's rules")
    end = page.index("// MARK: - Opening the page")
    with tempfile.TemporaryDirectory(prefix="steam-branches-") as tmp:
        t = Path(tmp)
        (t / "BCDStore.swift").write_text(read(APP / "BCDStore.swift"))
        (t / "BCDGameDLC.swift").write_text(read(APP / "BCDGameDLC.swift"))   # the page's rules name the DLC question
        (t / "BCDGameVersion.swift").write_text(page_rules)
        (t / "Rules.swift").write_text("import Combine\nimport Foundation\nimport SwiftUI\n\n" + page[start:end])
        shutil.copy(R / "tests/host/steam_branches_checks.swift", t / "Main.swift")
        r = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(t / "rules"),
                            str(t / "BCDStore.swift"), str(t / "BCDGameDLC.swift"), str(t / "BCDGameVersion.swift"), str(t / "Rules.swift"), str(t / "Main.swift")],
                           capture_output=True, text=True)
        check("the section's rules compile on their own with the page's rules and BCDStore.swift", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(t / "rules"), "-AppleLocale", "en_US", "-AppleLanguages", "(en)"], capture_output=True, text=True, timeout=120)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n")))
            check("the section's rules hold (the choice, the download row, the beta code, the words)", r.returncode == 0, (r.stdout + r.stderr)[-2500:])

    # The install record: a public install is the record of before, byte for byte; a beta names its branch in both sections.
    with tempfile.TemporaryDirectory(prefix="steam-branches-record-") as tmp:
        t = Path(tmp)
        (t / "stubs.swift").write_text("import Foundation\n")
        shutil.copy(R / "tests/host/steam_branches_record.swift", t / "main.swift")
        r = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(t / "writer"), str(t / "main.swift"),
                            str(APP / "SwiftSteam/Install/AppManifestWriter.swift"), str(APP / "SteamKeyValues.swift")], capture_output=True, text=True)
        check("the install record writer compiles on its own with the key-value reader", r.returncode == 0, (r.stderr or r.stdout)[-2000:])
        if r.returncode == 0:
            (t / "public").mkdir()
            (t / "beta").mkdir()
            public = subprocess.run([str(t / "writer"), str(t / "public")], capture_output=True, text=True, timeout=60).stdout
            beta = subprocess.run([str(t / "writer"), str(t / "beta"), "preview"], capture_output=True, text=True, timeout=60).stdout
            check("a public install's record is the one written before version selection, byte for byte", public == RECORD_PUBLIC, public)
            check("a beta install's record names the beta in UserConfig and MountedConfig, and is otherwise that record", beta == RECORD_BETA, beta)

print("PASS: Steam versions" if ok else "FAIL: Steam versions")
sys.exit(0 if ok else 1)
