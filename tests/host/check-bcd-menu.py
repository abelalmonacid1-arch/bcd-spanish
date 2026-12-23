#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Paulo Eduardo Correa (pauloec): the native iPhone Duo interface (Liquid Glass, system tabs, controller navigation, Windows desktop on Home), from thebcd69/bcd-games pull request #43; GPL-3.0-only, modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""BCD's menus: a game's menu on its card (app/Madeira/BCDMenu.swift; docs/BCD-UI-ARCHITECTURE.md)
and the Library's sort menu.
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
MENU = APP / "BCDMenu.swift"

ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


menu = MENU.read_text()
page = (APP / "BCDGamePage.swift").read_text()


# ---- the menu's rules, compiled and run ---------------------------------------------------------------------
swiftc = shutil.which("xcrun")
if not swiftc:
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    rules_start = page.index("// MARK: - The page's rules")
    rules_end = page.index("// MARK: - Opening the page")
    model_end = menu.index("// MARK: - A game's button")
    with tempfile.TemporaryDirectory(prefix="bcd-menu-") as tmp:
        t = Path(tmp)
        (t / "BCDStore.swift").write_text((APP / "BCDStore.swift").read_text())
        (t / "BCDGameDLC.swift").write_text((APP / "BCDGameDLC.swift").read_text())   # the page's model asks the DLC question
        (t / "Rules.swift").write_text("import Combine\nimport Foundation\nimport SwiftUI\n\n" + page[rules_start:rules_end])
        (t / "Menu.swift").write_text("import SwiftUI\n\n" + menu[menu.index("// MARK: - What a menu holds"):model_end])
        (t / "Main.swift").write_text((Path(__file__).resolve().parent / "bcd_menu_checks.swift").read_text())
        # The question's view is the page's (BCDGamePage.swift, outside the rules): the model needs only its type.
        r = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(t / "rules")]
                           + [str(t / n) for n in ("BCDStore.swift", "BCDGameDLC.swift", "Rules.swift", "Menu.swift", "Main.swift")],
                           capture_output=True, text=True)
        check("the menu's rules compile on their own with BCDStore.swift and the page's rules", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(t / "rules"), "-AppleLocale", "en_US", "-AppleLanguages", "(en)"],
                               capture_output=True, text=True, timeout=120)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n")))
            check("the menu's rules hold (items, questions, actions, X)", r.returncode == 0, r.stderr[-2000:])


print("PASS: BCD menus" if ok else "FAIL: BCD menus")
sys.exit(0 if ok else 1)
