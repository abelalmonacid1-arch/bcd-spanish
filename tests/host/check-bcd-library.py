#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Paulo Eduardo Correa (pauloec): the native iPhone Duo interface (Liquid Glass, system tabs, controller navigation, Windows desktop on Home), from thebcd69/bcd-games pull request #43; GPL-3.0-only, modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""BCD's Library tab and Add a game (app/Madeira/BCDLibraryView.swift, BCDAddGame.swift;
docs/BCD-UI-ARCHITECTURE.md, docs/research/parity-2026-10-18.md B2, B6, B9, B12, B15, B17, B18,
A13, C20).
"""
# Modified 2026-11-04.
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
LIBRARY = APP / "BCDLibraryView.swift"
ADD = APP / "BCDAddGame.swift"

ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
ap.add_argument("--no-preview", action="store_true")
args = ap.parse_args()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


library, add = LIBRARY.read_text(), ADD.read_text()


# ---- the rules of Add a game, compiled and run -----------------------------------------------------
TEST = r'''
import Foundation
@main struct Main {
    static func main() {
        var failures = 0
        func check(_ what: String, _ ok: Bool) { print((ok ? "ok   " : "FAIL ") + what); if !ok { failures += 1 } }
        check("a path's folder", BCDDrivePath.parent("Games/Warcraft III/war3.exe") == "Games/Warcraft III"
              && BCDDrivePath.parent("setup.exe") == "")
        check("a path as it reads", BCDDrivePath.trail("") == "drive_c" && BCDDrivePath.trail("Games/Warcraft III") == "drive_c › Games › Warcraft III")
        check("a batch file", BCDDriveItem(name: "start.BAT", path: "x/start.BAT", folder: false).batch
              && BCDDriveItem(name: "start.cmd", path: "x/start.cmd", folder: false).batch
              && !BCDDriveItem(name: "war3.exe", path: "war3.exe", folder: false).batch
              && !BCDDriveItem(name: "a.bat", path: "a.bat", folder: true).batch)
        check("a program's line", BCDProgramInfo(title: "x", windowsPath: "C:\\x.exe", bits: 32, api: "D3D9").summary == "32-bit · Direct3D 9"
              && BCDProgramInfo(title: "x", windowsPath: "C:\\x.exe", bits: 64, api: nil).summary == "64-bit"
              && BCDProgramInfo(title: "x", windowsPath: "C:\\x.bat", bits: 0, api: nil).summary.hasPrefix("A batch file"))
        print(failures == 0 ? "add a game rules: all passed" : "add a game rules: \(failures) failed")
        exit(failures == 0 ? 0 : 1)
    }
}
'''
if not shutil.which("xcrun"):
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    rules = add[:add.index("// MARK: - The screen")]
    with tempfile.TemporaryDirectory(prefix="bcd-add-game-") as tmp:
        t = Path(tmp)
        (t / "Rules.swift").write_text(rules)
        (t / "Main.swift").write_text(TEST)
        r = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(t / "rules"),
                            str(t / "Rules.swift"), str(t / "Main.swift")], capture_output=True, text=True)
        check("the rules of Add a game compile on their own", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(t / "rules")], capture_output=True, text=True, timeout=60)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n")))
            check("the rules of Add a game hold", r.returncode == 0, r.stderr[-2000:])
    sort_start = library.index("/// The classic library's Sort by choices")
    sort_end = library.index("enum BCDLibraryFilter")
    with tempfile.TemporaryDirectory(prefix="bcd-sort-") as tmp:
        t = Path(tmp)
        (t / "BCDStore.swift").write_text((APP / "BCDStore.swift").read_text())
        (t / "Sort.swift").write_text("import SwiftUI\n\n" + library[sort_start:sort_end])
        (t / "Main.swift").write_text((Path(__file__).resolve().parent / "bcd_library_sort_checks.swift").read_text())
        r = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(t / "sort"),
                            str(t / "BCDStore.swift"), str(t / "Sort.swift"), str(t / "Main.swift")], capture_output=True, text=True)
        check("the library's sort rules compile on their own with BCDStore.swift", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(t / "sort"), "-AppleLocale", "en_US", "-AppleLanguages", "(en)"], capture_output=True, text=True, timeout=60)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n")))
            check("the library's sort rules hold", r.returncode == 0, r.stderr[-2000:])
    if args.no_preview:
        print("SKIP the preview build (--no-preview)")
    else:
        with tempfile.TemporaryDirectory(prefix="bcd-library-preview-") as tmp:
            r = subprocess.run([sys.executable, str(R / "tools/ui-preview.py"), "--build-only", "--out", tmp],
                               capture_output=True, text=True, timeout=1800)
            check("the preview build compiles (tools/ui-preview.py --build-only)", r.returncode == 0, (r.stdout + r.stderr)[-3000:])


print("PASS: BCD library and Add a game" if ok else "FAIL: BCD library and Add a game")
sys.exit(0 if ok else 1)
