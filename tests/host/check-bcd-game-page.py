#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Paulo Eduardo Correa (pauloec): the native iPhone Duo interface (Liquid Glass, system tabs, controller navigation, Windows desktop on Home), from thebcd69/bcd-games pull request #43; GPL-3.0-only, modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""BCD's game page (app/Madeira/BCDGamePage.swift; docs/BCD-UI-ARCHITECTURE.md)."""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
PAGE = APP / "BCDGamePage.swift"

ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
ap.add_argument("--no-preview", action="store_true")
args = ap.parse_args()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


page = PAGE.read_text()

# ---- the page's rules, compiled and run -------------------------------------------------------------
TEST = (Path(__file__).resolve().parent / "bcd_game_page_checks.swift").read_text()

swiftc = shutil.which("xcrun")
if not swiftc:
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    start = page.index("// MARK: - The page's rules")
    end = page.index("// MARK: - Opening the page")
    with tempfile.TemporaryDirectory(prefix="bcd-game-page-") as tmp:
        t = Path(tmp)
        (t / "BCDStore.swift").write_text((APP / "BCDStore.swift").read_text())
        (t / "BCDGameDLC.swift").write_text((APP / "BCDGameDLC.swift").read_text())   # the question before a first install (the model asks it)
        (t / "Rules.swift").write_text("import Combine\nimport Foundation\nimport SwiftUI\n\n" + page[start:end])
        (t / "Main.swift").write_text(TEST)
        r = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(t / "rules"),
                            str(t / "BCDStore.swift"), str(t / "BCDGameDLC.swift"), str(t / "Rules.swift"), str(t / "Main.swift")],
                           capture_output=True, text=True)
        check("the page's rules compile on their own with BCDStore.swift", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            # The same words on every Mac: English, whatever this Mac's language.
            r = subprocess.run([str(t / "rules"), "-AppleLocale", "en_US", "-AppleLanguages", "(en)"],
                               capture_output=True, text=True, timeout=120)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n")))
            check("the page's rules hold (states, questions, actions)", r.returncode == 0, r.stderr[-2000:])
            # The date helpers again in zones with other offsets and clock changes (the first run used this Mac's).
            for zone in ("Asia/Kolkata", "Asia/Kathmandu", "America/Los_Angeles", "Pacific/Auckland", "Australia/Lord_Howe", "Pacific/Kiritimati", "Pacific/Pago_Pago"):
                r = subprocess.run([str(t / "rules"), "-datesOnly"], capture_output=True, text=True, timeout=120,
                                   env=dict(os.environ, TZ=zone))
                check(f"the date helpers give Foundation's text in {zone}", r.returncode == 0, (r.stdout + r.stderr)[-1500:])

    # The preview build: every BCD screen file but the engine-bound ones, with the sample data.
    if args.no_preview:
        print("SKIP the preview build (--no-preview)")
    else:
        with tempfile.TemporaryDirectory(prefix="bcd-game-preview-") as tmp:
            r = subprocess.run([sys.executable, str(R / "tools/ui-preview.py"), "--build-only", "--out", tmp],
                               capture_output=True, text=True, timeout=1800)
            check("the preview build compiles (tools/ui-preview.py --build-only)", r.returncode == 0, (r.stdout + r.stderr)[-3000:])


print("PASS: BCD game page" if ok else "FAIL: BCD game page")
sys.exit(0 if ok else 1)
