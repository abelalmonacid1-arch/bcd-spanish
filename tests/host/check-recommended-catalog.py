#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Settings > Recommended settings: the catalog of the recommended list the app is using (round 707, the owner's request).

Behaviour (every host with swiftc; --require-swift makes a missing swiftc a failure):
  - app/Madeira/BCDRecommendedCatalog.swift (the pure model: stores, search, filter, groups, which build has a line) and
    app/Madeira/RecommendedCatalogAdapter.swift (the list's own types into the model, and which file is the list in use) compiled with the
    app's list code (GameRecommendationsList.swift, GameRecommendations.swift, GameRecommendationsSource.swift) and run by
    tests/host/recommended_catalog_checks.swift over the committed recommended/recommendations.json. Python works out the stores and the switches
    of every rule by itself and hands them over, so the Swift side is held to a second reading of the same rules; the lines this build
    writes are held to what the app itself writes (RecommendationRule.recommendation) for every rule, ten builds and both device sizes.

  check-recommended-catalog.py [--require-swift] [--preview]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
ap.add_argument("--preview", action="store_true", help="also build the preview app (tools/ui-preview.py --build-only)")
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)) if detail and not cond else ""))
    if not cond:
        failures += 1


CORE, ADAPTER = "BCDRecommendedCatalog.swift", "RecommendedCatalogAdapter.swift"

# ---- behaviour -------------------------------------------------------------------------------------------------------------
data = json.loads((R / "recommended/recommendations.json").read_text())
EPIC_NOTE = re.compile(r"\bEpic (?:Games )?(?:Store|copy|copies|version)\b|\bfrom (?:the )?Epic\b|\bEpic'?s? (?:Store|copy|copies)\b|\bEpic/", re.I)


def stores(rule):
    match = rule.get("match") or {}
    programs = match.get("programs", [])
    out = set()
    if match.get("steamAppIDs") or match.get("steamFolders") or any(p.get("steam") is True for p in programs):
        out.add("steam")
    if any(p.get("steam") is not True for p in programs):
        out.add("drmFree")
    head = rule["id"].replace("-", " ") + " " + rule["title"]
    notes_ = rule.get("notes", [])
    if re.search(r"\bepic\b", head, re.I) or any(EPIC_NOTE.search(n) for n in notes_):
        out.add("epic")
    if re.search(r"\bgog\b", head, re.I) or any(re.search(r"\bgog\b", n, re.I) for n in notes_):
        out.add("gog")
    return out


def switches(rule):
    s = rule.get("switches", {})
    out = []

    def onoff(v):
        return "On" if v else "Off"
    for key, label in (("avx", "AVX"), ("nvidia", "Report an NVIDIA GPU"), ("wineVCRT", "Wine's C++ runtime"), ("fastSync", "Fast synchronization"),
                       ("semaphoreFastPath", "Fast semaphore waits")):
        if key in s:
            out.append(f"{label}={onoff(s[key])}")
    if "fpsMode" in s:
        out.append("FPS limit=" + {1: "60", 3: "30", 4: "40", 0: "Display maximum", 2: "Uncapped"}.get(s["fpsMode"], str(s["fpsMode"])))
    if "resolution" in s:
        out.append("Resolution=" + ("This screen's shape at 720 lines" if s["resolution"] == "screen@720" else s["resolution"].replace("x", " × ")))
    if "display" in s:
        out.append("Aspect & scaling=" + {"fit": "Fit", "fill": "Fill", "stretch": "Stretch", "aspect": "Aspect"}.get(s["display"], s["display"]))
    return out


expected = {"rules": len(data["rules"]), "version": data["version"], "generated": data["generated"],
            "stores": {k: [r["id"] for r in data["rules"] if k in stores(r)] for k in ("steam", "epic", "gog", "drmFree")},
            "switches": {r["id"]: switches(r) for r in data["rules"] if switches(r)}}
check(all(len(expected["stores"][k]) > 0 for k in expected["stores"]) and len(expected["stores"]["gog"]) >= 3 and len(expected["stores"]["epic"]) >= 10,
      "the list has rules in every store (Steam %d, Epic %d, GOG %d, DRM-free / any copy %d)" % tuple(len(expected["stores"][k]) for k in ("steam", "epic", "gog", "drmFree")))
swiftc = shutil.which("swiftc")
if not swiftc:
    check(not args.require_swift, "swiftc on the host (behaviour checks)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-catalog-") as t:
        tmp = Path(t)
        (tmp / "expected.json").write_text(json.dumps(expected))
        (tmp / "stubs.swift").write_text('''
import Foundation
final class LogStore {
    static let shared = LogStore()
    enum Level { case info, error }
    func log(_ message: String, level: Level = .info) {}
}
struct ConfigOption { let key: String; let category: String }
enum ConfigCatalog { static let generated: [ConfigOption] = [] }
''')
        shutil.copy(R / "tests/host/recommended_catalog_checks.swift", tmp / "main.swift")
        exe = tmp / "run"
        b = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(exe)]
                           + [str(APP / n) for n in ("GameRecommendations.swift", "GameRecommendationsList.swift", "GameRecommendationsSource.swift", CORE, ADAPTER)]
                           + [str(tmp / "stubs.swift"), str(tmp / "main.swift")], capture_output=True, text=True)
        check(b.returncode == 0, "the model, the adapter, the app's list code and the checks compile on the host", b.stderr[-2500:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=600,
                               env=dict(os.environ, BCD_RECS_JSON=str(R / "recommended/recommendations.json"), BCD_RECS_EXPECTED=str(tmp / "expected.json")))
            lines = r.stdout.splitlines()
            bad = [l for l in lines if l.startswith("FAIL") or l.startswith("     ")]
            summary = [l for l in lines if l.startswith("recommended catalog:")]
            for l in lines:
                if l.strip().startswith("build "):
                    print("      " + l.strip())
            check(r.returncode == 0 and summary, summary[0] if summary else "the catalog's rules", "\n      ".join(bad[:14]) + r.stderr[-400:])

if args.preview or os.environ.get("BCD_CHECK_PREVIEW"):
    out = Path(tempfile.mkdtemp(prefix="bcd-catalog-preview-"))
    b = subprocess.run([sys.executable, str(R / "tools/ui-preview.py"), "--build-only", "--out", str(out)], capture_output=True, text=True)
    check(b.returncode == 0, "the preview app builds without the engine, with the catalog page and its sample", (b.stdout + b.stderr)[-1500:])
    shutil.rmtree(out, ignore_errors=True)

print("check-recommended-catalog: " + ("PASS" if failures == 0 else f"{failures} FAILED"))
sys.exit(0 if failures == 0 else 1)
