#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Steam Workshop in BCD (app/Madeira/BCDWorkshop.swift, BCDSteamWorkshop/SteamWorkshopFiles.swift; docs/STEAM_LIBRARY.md, "Steam Workshop").

Never contacts Steam. Compiles and runs:
SteamWorkshopFiles.swift (items, requests, Valve's record) under AddressSanitizer, and the pages' rules (BCDWorkshop.swift) with the page's
rules. (A whole item download runs in tests/host/check-steam-library.py, through a local content server.)
Run with python3; --require-swift fails when xcrun swiftc is missing (the macOS build runner).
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
SHOP = APP / "BCDSteamWorkshop"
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


rules, page = read(APP / "BCDWorkshop.swift"), read(APP / "BCDGamePage.swift")

if not shutil.which("xcrun"):
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    swiftc = ["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5"]
    # The items, the requests and Valve's record, under AddressSanitizer.
    with tempfile.TemporaryDirectory(prefix="steam-workshop-files-") as tmp:
        t = Path(tmp)
        shutil.copy(R / "tests/host/steam_workshop_files_checks.swift", t / "checks.swift")
        build = subprocess.run(swiftc + ["-sanitize=address", "-o", str(t / "check"), str(t / "checks.swift"), str(SHOP / "SteamWorkshopFiles.swift"),
                                         str(APP / "SwiftSteam/Proto/SteamProtoMessages.swift"), str(APP / "SwiftSteam/Core/SteamError.swift"),
                                         str(APP / "SteamKeyValues.swift"), str(APP / "SteamInstall.swift"), str(APP / "ExternalStorage.swift")],
                               capture_output=True, text=True)
        check("SteamWorkshopFiles.swift compiles on the host with the protobuf helpers", build.returncode == 0, (build.stderr or build.stdout)[-3000:])
        if build.returncode == 0:
            run = subprocess.run([str(t / "check")], env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"), capture_output=True, text=True, timeout=300)
            print("\n".join("     " + line for line in run.stdout.strip().split("\n")))
            check("the Workshop's items, requests and record hold under AddressSanitizer", run.returncode == 0, (run.stdout + run.stderr)[-2500:])
    # The pages' rules.
    start = page.index("// MARK: - The page's rules")
    end = page.index("// MARK: - Opening the page")
    with tempfile.TemporaryDirectory(prefix="steam-workshop-ui-") as tmp:
        t = Path(tmp)
        (t / "BCDStore.swift").write_text(read(APP / "BCDStore.swift"))
        (t / "BCDGameDLC.swift").write_text(read(APP / "BCDGameDLC.swift"))
        (t / "BCDWorkshop.swift").write_text(rules)
        (t / "Rules.swift").write_text("import Combine\nimport Foundation\nimport SwiftUI\n\n" + page[start:end])
        shutil.copy(R / "tests/host/steam_workshop_ui_checks.swift", t / "Main.swift")
        r = subprocess.run(swiftc + ["-o", str(t / "rules"), str(t / "BCDStore.swift"), str(t / "BCDGameDLC.swift"), str(t / "BCDWorkshop.swift"),
                                     str(t / "Rules.swift"), str(t / "Main.swift")], capture_output=True, text=True)
        check("the pages' rules compile on their own with the page's rules and BCDStore.swift", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(t / "rules"), "-AppleLocale", "en_US", "-AppleLanguages", "(en)"], capture_output=True, text=True, timeout=120)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n")))
            check("the pages' rules hold (captions, the card's actions, the questions, the words)", r.returncode == 0, (r.stdout + r.stderr)[-2500:])

print("PASS: Steam Workshop" if ok else "FAIL: Steam Workshop")
sys.exit(0 if ok else 1)
