#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Bogdan Seniuc: code taken from https://github.com/thebcd69/bcd-games (pull request #55 by bogsen)
# under GPL-3.0-only and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""Steam DLC for the games BCD downloads (app/Madeira/BCDSteamDLC/, BCDGameDLC.swift; docs/STEAM_LIBRARY.md, "DLC").

Never contacts Steam. Compiles the DLC rules with the production SteamAppInfo,
SteamKeyValues, SteamInstall and AppManifestWriter (and the VDF parser of SteamLibraryFetcher) on this Mac and runs
them on synthetic fixtures:

  - owned-DLC detection: a base game's product info (a DLC list, DLC depots, depots for other platforms, languages,
    low-violence copies, a depot another app owns, a DLC with no manifest) against license packages (binary VDF
    `appids` lists): owned with files, owned without files, not owned;
  - depot selection: with no DLC chosen the list is exactly today's (same depots, same order); with DLC the
    depots they add, nothing else; the 32-bit fallback is followed;
  - the job: a first install, an update, a DLC taken away, an installed DLC the account lost or the game dropped;
  - the install record: the DLC depots in InstalledDepots with manifest, size and `dlcappid`; with no DLC the
    record is today's byte for byte; the record read back; rewritten without a removed DLC;
  - taking a DLC's files away: only what no depot that stays holds, found without case, never through a link;
  - the player's choice file; the [steam-dlc] log lines (no account data).

Run with python3; --require-swift fails when xcrun swiftc is missing (the macOS build runner).
"""
import argparse
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
DLC = APP / "BCDSteamDLC"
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


# ------------------------------------------------------------------------------ the rules, compiled
def vdf_text(depots, listofdlc=None, appid=1000, name="Test Game", build=777):
    def depot(did, **kw):
        body = []
        cfg = []
        for k in ("oslist", "osarch", "language", "lowviolence"):
            if k in kw:
                cfg.append(f'"{k}" "{kw[k]}"')
        if cfg:
            body.append('"config" { ' + " ".join(cfg) + " }")
        for k in ("dlcappid", "depotfromapp"):
            if k in kw:
                body.append(f'"{k}" "{kw[k]}"')
        if "gid" in kw:
            body.append(f'"manifests" {{ "public" {{ "gid" "{kw["gid"]}" "size" "{kw.get("size", 0)}" "download" "{kw.get("download", 0)}" }} }}')
        return f'"{did}" {{ ' + " ".join(body) + " }"
    ext = f'"extended" {{ "listofdlc" "{listofdlc}" }}' if listofdlc is not None else ""
    return (f'"appinfo"\n{{\n"appid" "{appid}"\n"common" {{ "name" "{name}" "type" "game" "oslist" "windows" }}\n{ext}\n'
            f'"config" {{ "installdir" "{name}" }}\n"depots"\n{{\n' + "\n".join(depot(d, **kw) for d, kw in depots) +
            f'\n"branches" {{ "public" {{ "buildid" "{build}" }} }}\n}}\n}}\n')


def package(apps, depots=()):
    def entry(i, v):
        return b"\x02" + str(i).encode() + b"\0" + struct.pack("<I", v)
    body = b"\x00appids\0" + b"".join(entry(i, a) for i, a in enumerate(apps)) + b"\x08"
    body += b"\x00depotids\0" + b"".join(entry(i, d) for i, d in enumerate(depots)) + b"\x08"
    return b"\x00" + b"4321\0" + entry("packageid", 4321) + body + b"\x08\x08"


FIXTURES = {
    "base.vdf": vdf_text([
        (1001, dict(oslist="windows", osarch="64", gid=111, size=1000, download=500)),
        (1002, dict(oslist="windows", language="english", gid=112, size=100, download=50)),
        (1003, dict(oslist="windows", language="german", gid=113, size=100, download=50)),
        (1004, dict(oslist="macos", gid=114, size=100, download=50)),
        (2011, dict(oslist="windows", dlcappid=2001, gid=211, size=400, download=200)),
        (2012, dict(oslist="windows", osarch="64", dlcappid=2001, gid=212, size=150, download=90)),
        (2013, dict(oslist="windows", language="german", dlcappid=2001, gid=213, size=10, download=5)),
        (2021, dict(oslist="windows", dlcappid=2002, gid=221, size=60, download=30)),
        (2031, dict(oslist="macos", dlcappid=2003, gid=231, size=10, download=5)),
        (2041, dict(oslist="windows", dlcappid=2004, gid=241, size=70, download=35)),
        (2051, dict(oslist="windows", dlcappid=2005)),
        (2061, dict(oslist="windows", dlcappid=2001, depotfromapp=9999, gid=261, size=5, download=3)),
        (2071, dict(oslist="windows", dlcappid=2001, lowviolence=1, gid=271, size=5, download=3)),
        (2081, dict(oslist="windows", dlcappid=2007, gid=281, size=20, download=10)),
    ], listofdlc="2001,2002,2003,2004,2005,1000,2001"),
    "plain.vdf": vdf_text([(1001, dict(oslist="windows", osarch="64", gid=111, size=1000, download=500))]),
    "old32.vdf": vdf_text([
        (3001, dict(oslist="windows", osarch="32", gid=301, size=100, download=50)),
        (3111, dict(oslist="windows", osarch="32", dlcappid=3101, gid=311, size=10, download=5)),
        (3112, dict(oslist="windows", osarch="64", dlcappid=3101, gid=312, size=10, download=5)),
    ], listofdlc="3101", appid=3000, name="Old Game"),
}
# A game whose DLC mostly declare their depots themselves (X-Plane 12's maps): the game lists 4103's depot without a manifest and 4104's
# with one; 4101 and 4102 have no depot in the game's list at all.
FIXTURES.update({
    "xp.vdf": vdf_text([
        (4001, dict(oslist="windows", osarch="64", gid=401, size=9000, download=4000)),
        (4011, dict(oslist="windows", dlcappid=4103)),
        (4012, dict(oslist="windows", dlcappid=4104, gid=412, size=70, download=35)),
    ], listofdlc="4101,4102,4103,4104,4105", appid=4000, name="Flight Game"),
    # 4101: a Windows depot, a macOS depot, a German-language one, one without a manifest.
    "dlc4101.vdf": vdf_text([
        (4111, dict(oslist="windows", gid=4111, size=800, download=400)),
        (4112, dict(oslist="macos", gid=4112, size=800, download=400)),
        (4113, dict(oslist="windows", language="german", gid=4113, size=9, download=4)),
        (4114, dict(oslist="windows")),
    ], appid=4101, name="Scenery Europe").replace('"type" "game"', '"type" "DLC"'),
    # 4102: only a depot another app owns (the game lists it itself): nothing to install.
    "dlc4102.vdf": vdf_text([(4121, dict(oslist="windows", depotfromapp=4000, gid=4121, size=5, download=2))],
                            appid=4102, name="Scenery Asia").replace('"type" "game"', '"type" "DLC"'),
    # 4103: supplies the manifest of the depot the game lists without one; 4104: lists the depot the game lists with a manifest, too.
    "dlc4103.vdf": vdf_text([(4011, dict(oslist="windows", gid=4031, size=300, download=150))],
                            appid=4103, name="Airports").replace('"type" "game"', '"type" "DLC"'),
    "dlc4104.vdf": vdf_text([(4012, dict(oslist="windows", gid=9999, size=1, download=1))],
                            appid=4104, name="Aircraft Pack").replace('"type" "game"', '"type" "DLC"'),
})
BINARIES = {"pkg-a.bin": package([1000, 2001, 2002, 2003, 2005], [1001, 2011]), "pkg-b.bin": package([2006, 2007], [2081]),
            "pkg-x.bin": package([4000, 4101, 4102, 4103, 4104], [4001])}

if not shutil.which("xcrun"):
    check("xcrun swiftc is here for the Swift parts", not args.require_swift)
else:
    fetcher_text = read(APP / "SwiftSteam/Library/SteamLibraryFetcher.swift")
    vdf_parser = "import Foundation\n\n" + fetcher_text[fetcher_text.index("// MARK: - Simple VDF Binary Parser"):]
    with tempfile.TemporaryDirectory(prefix="steam-dlc-") as tmp:
        t = Path(tmp)
        (t / "fixtures").mkdir()
        for name, text in FIXTURES.items():
            (t / "fixtures" / name).write_text(text)
        for name, data in BINARIES.items():
            (t / "fixtures" / name).write_bytes(data)
        (t / "VDF.swift").write_text(vdf_parser)
        # SteamAppInfo.swift's SteamLanguage (the game language, English unless chosen) logs and reads bcd.cfg.
        (t / "stubs.swift").write_text("import Foundation\nenum SteamLog { static func event(_ m: String) {}; static func trace(_ m: @autoclosure () -> String) {} }\n"
                                       "enum MadeiraConfig { static func get(_ key: String) -> String? { nil }\n"
                                       "    @discardableResult static func set(_ key: String, _ value: String?) -> Bool { true } }\n")
        sources = [t / "VDF.swift", t / "stubs.swift", APP / "SwiftSteam/Library/SteamAppInfo.swift", APP / "SteamKeyValues.swift", APP / "SteamInstall.swift", APP / "ExternalStorage.swift",
                   APP / "SwiftSteam/Install/AppManifestWriter.swift", DLC / "BCDSteamDLC.swift"]
        shutil.copy(R / "tests/host/steam_dlc_checks.swift", t / "main.swift")
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(t / "rules"), str(t / "main.swift")] + [str(s) for s in sources],
                           capture_output=True, text=True)
        check("the DLC rules compile on their own with the production app info, record writer and VDF parser", r.returncode == 0,
              (r.stderr or r.stdout)[-3000:])
        if r.returncode == 0:
            r = subprocess.run([str(t / "rules"), str(t / "fixtures")], capture_output=True, text=True, timeout=120)
            print("\n".join("     " + line for line in r.stdout.strip().split("\n")))
            check("the DLC rules hold (detection, selection, the job, the record, removal, the choice, the log)", r.returncode == 0,
                  (r.stdout + r.stderr)[-2500:])

print("PASS: Steam DLC" if ok else "FAIL: Steam DLC")
sys.exit(0 if ok else 1)
