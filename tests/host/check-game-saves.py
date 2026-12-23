#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Save backups per game (round 603): app/Madeira/BCDSaveBackups/, BCDGameSaves.swift.

Never starts a game and never touches the real prefix.
Compiles the rules, the file side and the job on this Mac (with the production zip writer and reader cut out of
SavesAndShortcuts.swift) and runs them on a prefix built in a scratch folder: where the saves are found from a session's
changes, the backup zip, the restore (other files stay, hostile entry names refused), the names, the rotation, the
size limits, the automatic job (new saves, unchanged saves, nothing known). Then compiles the section's words and
rows (BCDGameSaves.swift) with the page's rules and runs them.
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
SAVES = APP / "BCDSaveBackups"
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


# ------------------------------------------------------------------------------ compiled and run
if not shutil.which("xcrun"):
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    zip_src = read(APP / "SavesAndShortcuts.swift")
    writer = zip_src[zip_src.index("final class SaveZipWriter {"):zip_src.index("// MARK: - Zip reading")]
    reader = zip_src[zip_src.index("struct SaveZipReader {"):zip_src.index("// MARK: - Save backups")]
    support = ("import Foundation\nimport Compression\nimport zlib\n\nenum LibraryError: LocalizedError {\n    case message(String)\n"
               "    var errorDescription: String? { if case let .message(text) = self { return text }; return nil }\n}\n\n" + writer + "\n" + reader)
    with tempfile.TemporaryDirectory(prefix="game-saves-") as tmp:
        t = Path(tmp)
        (t / "ZipSupport.swift").write_text(support)
        shutil.copy(R / "tests/host/game_saves_host.swift", t / "main.swift")
        sources = [t / "main.swift", t / "ZipSupport.swift", SAVES / "GameSaveRules.swift", SAVES / "GameSaveBackups.swift", SAVES / "GameSaveWork.swift"]
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(t / "saves")] + [str(s) for s in sources], capture_output=True, text=True)
        check("the rules, the file side and the job compile on their own with the production zip writer and reader", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(t / "saves")], capture_output=True, text=True, timeout=300)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n") if line.startswith("FAIL") or line.startswith("     ") or "checks," in line))
            check("save backups hold (roots, backups, restore, rotation, limits, the job)", r.returncode == 0, (r.stdout + r.stderr)[-2500:])

        # the section's words and rows, with the page's rules
        page = read(APP / "BCDGamePage.swift")
        start = page.index("// MARK: - The page's rules")
        end = page.index("// MARK: - Opening the page")
        (t / "Rules.swift").write_text("import Combine\nimport Foundation\nimport SwiftUI\n\n" + page[start:end])
        shutil.copy(R / "tests/host/game_saves_ui_host.swift", t / "main.swift")
        for n in ("BCDStore.swift", "BCDGameDLC.swift", "BCDGameSaves.swift"):
            shutil.copy(APP / n, t / n)
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(t / "ui")]
                           + [str(t / n) for n in ("BCDStore.swift", "BCDGameDLC.swift", "BCDGameSaves.swift", "Rules.swift", "main.swift")],
                           capture_output=True, text=True)
        check("the section's rows compile with the page's rules", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(t / "ui"), "-AppleLocale", "en_US", "-AppleLanguages", "(en)"], capture_output=True, text=True, timeout=120)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n") if line.startswith("FAIL") or line.startswith("     ") or "checks," in line))
            check("the section's rows hold (rows, questions, notes, limits)", r.returncode == 0, (r.stdout + r.stderr)[-2500:])

print("PASS: game saves" if ok else "FAIL: game saves")
sys.exit(0 if ok else 1)
