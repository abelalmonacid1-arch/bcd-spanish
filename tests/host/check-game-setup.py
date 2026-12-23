#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Game setup (round 604): Windows version, components, CPU translation presets, game fixes, Wine desktop.
app/Madeira/BCDGameSetup/, BCDGameSetupRules.swift, BCDGameSetupTables.swift, BCDGameSetupPage.swift.

Never starts a game and never touches the real prefix.
Part B compiles the rules, the registry editor and the fix runner on this
Mac with DockReset.swift (the .reg editor they extend) and runs them on the template's real user.reg and system.reg and a prefix built
in a scratch folder. Part C compiles the sections' words and rows with the page's rules. Part D compiles the redistributable reader
with BCDCab.c and the production zip reader and runs it on cabinets this script builds (stored, nested in a program, LZX).
Run with python3; --require-swift fails when xcrun swiftc is missing (the macOS build runner).
"""
import argparse
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
SETUP = APP / "BCDGameSetup"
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


# ------------------------------------------------------------------------------ Parts B, C, D: compiled and run
if not shutil.which("xcrun"):
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    with tempfile.TemporaryDirectory(prefix="game-setup-") as tmp:
        t = Path(tmp)
        # B: the template's real registry files
        with tarfile.open(APP / "prefix-template.tar.gz") as tar:
            for name in ("user.reg", "system.reg"):
                (t / name).write_bytes(tar.extractfile("prefix/" + name).read())
        zip_src = read(APP / "SavesAndShortcuts.swift")
        writer = zip_src[zip_src.index("final class SaveZipWriter {"):zip_src.index("// MARK: - Zip reading")]
        reader = zip_src[zip_src.index("struct SaveZipReader {"):zip_src.index("// MARK: - Save backups")]
        support = ("import Foundation\nimport Compression\nimport zlib\n\nenum LibraryError: LocalizedError {\n    case message(String)\n"
                   "    var errorDescription: String? { if case let .message(text) = self { return text }; return nil }\n}\n\n" + writer + "\n" + reader)
        (t / "ZipSupport.swift").write_text(support)
        store = read(APP / "BCDStore.swift")
        (t / "dates.swift").write_text("import Foundation\n\nenum BCDFormat {\n" + store[store.index("    // dates-begin"):store.index("    // dates-end")] + "}\n")
        shutil.copy(R / "tests/host/game_setup_host.swift", t / "main.swift")
        sources = [t / "main.swift", t / "dates.swift", APP / "DockReset.swift", APP / "BCDGameSetupRules.swift", SETUP / "BCDRegistryEdit.swift", SETUP / "BCDGameFixRun.swift",
                   SETUP / "BCDExeIcon.swift", SETUP / "BCDWallpaper.swift", SETUP / "BCDSaveRedirect.swift", SETUP / "BCDPrefixKit.swift", APP / "BCDSaveBackups/GameSaveRules.swift", t / "ZipSupport.swift"]
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(t / "setup")] + [str(s) for s in sources], capture_output=True, text=True)
        check("the rules, the registry editor and the fix runner compile on their own with DockReset.swift", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(t / "setup"), str(t / "user.reg"), str(t / "system.reg"), str(APP / "arm64ec-windows/7zFM.exe"), str(APP / "aarch64-windows/notepad.exe")],
                               capture_output=True, text=True, timeout=300)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n") if line.startswith("FAIL") or line.startswith("     ") or "checks," in line))
            check("game setup holds (words, fixes, places, ini text, registry file edits, the runner)", r.returncode == 0, (r.stdout + r.stderr)[-2500:])

        # C: the sections' words and rows, with the page's rules
        page_src = read(APP / "BCDGamePage.swift")
        start = page_src.index("// MARK: - The page's rules")
        end = page_src.index("// MARK: - Opening the page")
        u = t / "ui"
        u.mkdir()
        (u / "Rules.swift").write_text("import Combine\nimport Foundation\nimport SwiftUI\n\n" + page_src[start:end])
        shutil.copy(R / "tests/host/game_setup_ui_host.swift", u / "main.swift")
        names = ("BCDStore.swift", "BCDGameDLC.swift", "BCDGameSetupRules.swift", "BCDGameSetupTables.swift", "BCDGameSetupPage.swift", "BCDGameStart.swift")
        for n in names:
            shutil.copy(APP / n, u / n)
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(u / "ui")] + [str(u / n) for n in names + ("Rules.swift", "main.swift")], capture_output=True, text=True)
        check("the sections' words and rows compile with the page's rules", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(u / "ui"), str(t / "supervisor.txt"), "-AppleLocale", "en_US", "-AppleLanguages", "(en)"], capture_output=True, text=True, timeout=120)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n") if line.startswith("FAIL") or line.startswith("     ") or "checks," in line))
            check("the sections hold (tables, presets, rows, notes, questions)", r.returncode == 0, (r.stdout + r.stderr)[-2500:])

        # The supervisor's file as the Swift side writes it, read by the helper's own C reader.
        if (t / "supervisor.txt").exists():
            hc = subprocess.run(["xcrun", "clang", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I" + str(R / "bcd-helper"), "-o", str(t / "file_test"), str(R / "bcd-helper/file_test.c")], capture_output=True, text=True)
            check("the helper's file reader compiles", hc.returncode == 0, hc.stderr[-1500:])
            if hc.returncode == 0:
                out = subprocess.run([str(t / "file_test"), str(t / "supervisor.txt")], capture_output=True, text=True).stdout.split("\n")
                check("the helper reads what the Swift side writes: game, program, second program, stop, wait and the two rules",
                      out[:9] == ["game=c:\\games\\foo", "program=foo.exe", "second=mapper.exe", "stop=1", "wait=5", "rules=2", "log=C:\\bcd-games\\ID-start.log", "rule1=1|1|Final Fantasy IX|1000", "rule2=3|1|Launcher|250"], out)

        # D: the redistributable reader
        d = t / "redist"
        d.mkdir()

        def cab(files, lzx=False):
            """A cabinet with one folder, stored (or marked LZX); files: [(name, bytes)]."""
            body = b"".join(data for _, data in files)
            cffiles = b""
            off = 0
            for name, data in files:
                cffiles += struct.pack("<IIHHHH", len(data), off, 0, 0x5A21, 0x6000, 0x20) + name.encode() + b"\0"
                off += len(data)
            header_size = 36 + 8
            coff_files = header_size
            coff_data = coff_files + len(cffiles)
            blocks = b""
            pos = 0
            n = 0
            while pos < len(body) or n == 0:
                chunk = body[pos:pos + 32768]
                blocks += struct.pack("<IHH", 0, len(chunk), len(chunk)) + chunk
                pos += len(chunk)
                n += 1
                if not chunk:
                    break
            total = coff_data + len(blocks)
            hdr = b"MSCF" + struct.pack("<IIIIIBBHHHHH", 0, total, 0, coff_files, 0, 3, 1, 1, len(files), 0, 1, 0)
            folder = struct.pack("<IHH", coff_data, n, 0x1503 if lzx else 0)
            return hdr + folder + cffiles + blocks

        def dll(tag):
            return b"MZ" + bytes([tag]) * 3000

        (d / "plain.cab").write_bytes(cab([("Docs\\readme.txt", b"hello"), ("Bin\\xinput1_3.dll", dll(1))]))
        inner = cab([("d3dx9_43.dll", dll(2))])
        outer = cab([("dx.cab", inner), ("other.txt", b"x" * 100)])
        (d / "nested.exe").write_bytes(b"MZ" + b"\x90" * 500 + b"junk MSCF not a cabinet" + b"\0" * 64 + outer + b"\0" * 32)
        with zipfile.ZipFile(d / "archive.zip", "w", zipfile.ZIP_STORED) as z:
            z.writestr("sub/xinput1_3.dll", dll(3))
            z.writestr("a.txt", "x")
        (d / "lzx.cab").write_bytes(cab([("xinput1_3.dll", dll(4))], lzx=True))
        (d / "empty.bin").write_bytes(b"\0" * 2048)
        (t / "cab-bridge.h").write_text('#include "%s"\n' % (APP / "BCDCab.h"))
        rd = t / "rd"
        rd.mkdir()
        shutil.copy(R / "tests/host/game_setup_redist_host.swift", rd / "main.swift")
        shutil.copy(t / "ZipSupport.swift", rd / "ZipSupport.swift")
        c = subprocess.run(["xcrun", "clang", "-c", "-O1", "-o", str(rd / "BCDCab.o"), str(APP / "BCDCab.c")], capture_output=True, text=True)
        check("BCDCab.c compiles on this Mac", c.returncode == 0, c.stderr[-1500:])
        if c.returncode == 0:
            r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-import-objc-header", str(t / "cab-bridge.h"), "-o", str(rd / "redist"),
                                str(rd / "main.swift"), str(rd / "ZipSupport.swift"), str(SETUP / "BCDGameFixRedist.swift"), str(rd / "BCDCab.o"), "-lz"],
                               capture_output=True, text=True)
            check("the redistributable reader compiles with BCDCab and the production zip reader", r.returncode == 0, (r.stderr or r.stdout)[-3000:])
            if r.returncode == 0:
                r = subprocess.run([str(rd / "redist"), str(d)], capture_output=True, text=True, timeout=120)
                print("\n".join("     " + line for line in r.stdout.strip().split("\n") if line.startswith("FAIL") or line.startswith("     ") or "checks," in line))
                check("the reader holds (cabinet, nested cabinet in a program, zip, LZX refused, no cabinet)", r.returncode == 0, (r.stdout + r.stderr)[-2500:])

print("PASS: game setup" if ok else "FAIL: game setup")
sys.exit(0 if ok else 1)
