#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Auto-tune (docs/AUTO-TUNE.md): the rules, the fixtures, the engine, the app side.

Auto-tune reads a tuned game's session log after the session (never during it), recognises
the failure and tries one known config line at the next start. On by default (Settings ›
Auto-tune, and each game's own switch); turned off it must be as if it did not exist. These checks hold it to that:

Structure (every host):
  - the rule table is current (build/tools/gen-autotune-rules.py --check) and sound: unique
    ids, "key = value" lines, keys the settings catalog knows, none of the never-list, no
    key only Swift or only bcd.cfg reads, valid fields, a reason and evidence each; a
    rule for a crash fixed in code (fixedIn) has no lines and names its build;
  - every rule is proved by at least one fixture; every fixture has its .expect.

Behaviour (swiftc; --require-swift makes its absence a failure):
  - every fixture replayed whole and in 4093- and 7-byte chunks gives its .expect's outcome,
    stage, rules, the game's error boxes and next line; a failure classified from the log
    alone (a killed run) stays a failure with the same rules when the session ended normally;
  - the engine checks (tests/host/autotune_engine_checks.swift): keep or revert, the one
    unchanged retry, stuck, the attempt limit, a new baseline after the user's own change,
    the user's keys, the override file, the scanner across chunk sizes, the outcomes;
  - the app side (tests/host/autotune_glue_checks.swift, AutoTune.swift with stubs): off,
    with a tuned game, a leftover marker and a state file on disk, every entry point leaves
    files, MADEIRA_CFG_GAME, the log and the offer untouched; on, the launch file, the
    marker, the analysis, a killed run's recovery and the question work.

  check-autotune.py [--require-swift] [--bless NAME...]
--bless writes NAME.expect from the current result (review it before committing).
"""
import argparse
import concurrent.futures
import importlib.util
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
FIX = R / "tests/fixtures/autotune"
CORE, GLUE, RULES_SWIFT = (APP / "AutoTuneCore.swift", APP / "AutoTune.swift",
                           APP / "AutoTuneRules.generated.swift")
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
ap.add_argument("--bless", nargs="*", default=None)
args = ap.parse_args()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + detail) if (detail and not cond) else ""))
    ok = ok and bool(cond)


# ---- rules ----------------------------------------------------------------------------
spec = importlib.util.spec_from_file_location("catalog", R / "build/tools/gen-config-catalog.py")
cat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cat)
gen = subprocess.run([sys.executable, str(R / "build/tools/gen-autotune-rules.py"), "--check"], capture_output=True, text=True)
check("AutoTuneRules.generated.swift is current", gen.returncode == 0, gen.stdout + gen.stderr)
spec = importlib.util.spec_from_file_location("autotune_rules", R / "build/tools/autotune_rules.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
rules = mod.RULES
catalog = (APP / "ConfigCatalog.generated.swift").read_text()
known = set(re.findall(r'ConfigOption\(key: "([^"]+)"', catalog)) | set(cat.OVERLAY)
# (cat.OVERLAY: build/tools/gen-config-catalog.py always emits these, so a key added there is in the catalog the full tree
# regenerates; the committed copy may lag until then, as it does for every new key, 2026-10-21.)
# Read by Swift from the game's own file only, or only from bcd.cfg: a layer line would do nothing.
NOT_FROM_LAYER = {"metalfx-upscale", "fps-limit", "env.MADEIRA_PAD_MODE", "pool", "wx", "usd-time", "d3d9", "metal-validation"}
LINE = re.compile(r"^([A-Za-z0-9._-]+) = (\S.*)$")
FIELDS = {"id", "lines", "priority", "all", "any", "none", "outcomes", "session", "api", "ramMinMB", "ramMaxMB",
          "minStage", "maxStage", "minBuild", "maxBuild", "imageMaxMB", "exeMaxMB", "exeMinMB", "memoryMinPct", "upgrade", "listUpgrade", "listUpgradeFailure", "noRetry", "reason",
          "evidence", "fixedIn", "noFix", "evaluateWhenRan", "ranOnly", "swapCapHit", "partialUserKeys", "bcCensusMinPct", "lead", "whenPlayed", "unansweredJITPoolRequest", "requires32BitFaultPC", "wowFreeVAMinMB", "requiresObservedFrames", "requiresQwaveLoaderThread",
          "requiresRepeatedShortAudioPasses"}
ids = [r["id"] for r in rules]
check("rule ids are unique", len(ids) == len(set(ids)))
for r in rules:
    bad = []
    if set(r) - FIELDS:
        bad.append("unknown fields %s" % sorted(set(r) - FIELDS))
    if "fixedIn" in r:
        # A crash only a change in Madeira fixes: no lines, the build that fixed it.
        if r.get("lines") != [] or not isinstance(r["fixedIn"], int) or r["fixedIn"] < 1 or r.get("upgrade") or r.get("noFix"):
            bad.append("a fixedIn rule has \"lines\": [], a build number and no upgrade")
    elif r.get("noFix"):
        # A failure no setting and no known build changes: no lines, no build, no upgrade.
        if r.get("lines") != [] or r["noFix"] is not True or r.get("upgrade") or r.get("listUpgrade") or r.get("noRetry"):
            bad.append("a noFix rule has \"lines\": [], noFix true and no upgrade or retry flag")
    elif not r.get("lines"):
        bad.append("no lines")
    if "evaluateWhenRan" in r and (r["evaluateWhenRan"] is not True or not (r.get("noFix") or r.get("fixedIn"))):
        # Round 624 (RETRO-2 RQ1): only a noFix rule may speak for a session scored ran/quit (it changes the text, never a setting).
        # 2026-11-01 (Messiah 9ACRYW): or a fixedIn rule, which has no lines either (a start that ends nothing, no crash).
        bad.append("evaluateWhenRan is true and only on a noFix or fixedIn rule")
    if "ranOnly" in r and (r["ranOnly"] is not True or r.get("evaluateWhenRan") is not True):
        # Round 624 (Fallout 4 voices): ranOnly narrows an evaluateWhenRan rule to sessions that played.
        bad.append("ranOnly is true and only on an evaluateWhenRan rule")
    if "whenPlayed" in r and (r["whenPlayed"] is not True or not r.get("lines") or any(k in r for k in (
            "fixedIn", "noFix", "evaluateWhenRan", "ranOnly", "outcomes", "upgrade", "listUpgrade", "listUpgradeFailure", "partialUserKeys", "noRetry"))):
        # Round 670 (owner 2026-11-18, I1): a rule for a session that played suggests lines; it has lines and none of the failure fields.
        bad.append("whenPlayed is true, with lines and none of the failure-only fields")
    if "swapCapHit" in r and r["swapCapHit"] is not True:
        # Round 630 (agent T2 S12): a rule that needs the swap file to have reached its cap says true; there is no "false".
        bad.append("swapCapHit is true when present")
    if "unansweredJITPoolRequest" in r and r["unansweredJITPoolRequest"] is not True:
        bad.append("unansweredJITPoolRequest is true when present")
    if "requires32BitFaultPC" in r and r["requires32BitFaultPC"] is not True:
        bad.append("requires32BitFaultPC is true when present")
    if "wowFreeVAMinMB" in r and (type(r["wowFreeVAMinMB"]) is not int or r["wowFreeVAMinMB"] < 4096):
        bad.append("wowFreeVAMinMB is at least the 4096 MB window")
    for k in ("requiresObservedFrames", "requiresQwaveLoaderThread", "requiresRepeatedShortAudioPasses"):
        if k in r and r[k] is not True:
            bad.append(f"{k} is true when present")
    if r.get("exeMinMB") is not None and r.get("exeMaxMB") is not None and r["exeMinMB"] > r["exeMaxMB"]:
        bad.append("exeMinMB above exeMaxMB")
    if r.get("minBuild") is not None and r.get("maxBuild") is not None and r["minBuild"] > r["maxBuild"]:
        bad.append("minBuild above maxBuild")
    for k in ("memoryMinPct", "bcCensusMinPct"):
        if r.get(k) is not None and not (isinstance(r[k], int) and 1 <= r[k] <= 100):
            bad.append("%s is a percentage" % k)
    if "partialUserKeys" in r and (r["partialUserKeys"] is not True or not any(l.startswith("swap-mb = ") for l in r.get("lines", []))
                                   or len(r["lines"]) < 2):
        # Night round 2026-11-11 (agent T3 S1): the rule may run without the player's own swap-mb, so it names swap-mb and more lines.
        bad.append("partialUserKeys is true and only on a rule with swap-mb and other lines")
    if "lead" in r and (not isinstance(r["lead"], str) or not r["lead"].strip() or not (r.get("noFix") or r.get("fixedIn"))):
        # Night round 2026-11-11 (agent G10 S4): the words that start a known stop's advice; only a noFix or fixedIn rule has one.
        bad.append("lead is a non-empty string and only on a noFix or fixedIn rule")
    for line in r.get("lines", []):
        m = LINE.match(line)
        if not m:
            bad.append("not 'key = value': %r" % line)
            continue
        k = m.group(1)
        if k not in known:
            bad.append("%s is not in the settings catalog" % k)
        if k in mod.NEVER:
            bad.append("%s is on the never-list (%s)" % (k, mod.NEVER[k]))
        if k in NOT_FROM_LAYER:
            bad.append("%s is not read from the game's layer" % k)
    if not r.get("all") or any(not s.get("has") or any(not h for h in s["has"]) for s in r.get("all", []) + r.get("any", []) + r.get("none", [])):
        bad.append("an empty signal")
    # round 630: a signal has its strings, an optional count and an optional sinceLaunch (true only)
    if any(set(s) - {"has", "count", "sinceLaunch"} or s.get("sinceLaunch") not in (None, True)
           for s in r.get("all", []) + r.get("any", []) + r.get("none", [])):
        bad.append("a signal with an unknown field")
    if set(r.get("outcomes", [])) - {"crashed", "killed", "hung", "exited-early"}:
        bad.append("unknown outcome")
    if r.get("session") not in (None, "library", "dock") or r.get("api") not in (None, "d3d11", "d3d12"):
        bad.append("bad session/api")
    if not r.get("reason") or not r.get("evidence"):
        bad.append("no reason or evidence")
    if not isinstance(r.get("priority"), int):
        bad.append("priority")
    check(f"rule {r['id']} is sound", not bad, "; ".join(bad))

# ---- fixtures -------------------------------------------------------------------------
logs = sorted(FIX.glob("*.log"))
expects = {p.stem for p in FIX.glob("*.expect")}
check(f"{len(logs)} fixtures, each with its .expect", logs and {p.stem for p in logs} == expects,
      "without: %s; orphaned: %s" % (sorted({p.stem for p in logs} - expects), sorted(expects - {p.stem for p in logs})))
proved = set()
for p in FIX.glob("*.expect"):
    proved.update(json.loads(p.read_text()).get("matched", [])[:1])
    proved.update(json.loads(p.read_text()).get("matched", []))
check("every rule is matched by at least one fixture", set(ids) <= proved, "unproved: %s" % sorted(set(ids) - proved))

# ---- behaviour --------------------------------------------------------------------------
swiftc = shutil.which("swiftc")
if not swiftc:
    if args.require_swift:
        check("Swift compiler available", False)
    else:
        print("SKIP: Swift compiler unavailable locally; macOS CI must run this check with --require-swift")
    print("PASS: auto-tune" if ok else "FAILED: auto-tune")
    sys.exit(0 if ok else 1)


def build(tmp, name, sources):
    exe = Path(tmp) / name
    b = subprocess.run([swiftc, "-parse-as-library", "-swift-version", "5", "-o", str(exe)] + [str(s) for s in sources],
                       capture_output=True, text=True)
    check(f"{name} compiles", b.returncode == 0, b.stderr[-3000:])
    return exe if b.returncode == 0 else None


KEYS = ("outcome", "stage", "matched", "dialogs", "status", "next", "suggest")   # "suggest": round 670 (I1), absent when nothing is suggested


def uk(exp):
    """Night round 2026-11-11 (agent T3 S1): the keys the player had set when the fixture's session ended (the .expect's "userKeys")."""
    return ["--user-keys", ",".join(exp["userKeys"])] if exp.get("userKeys") else []


with tempfile.TemporaryDirectory(prefix="madeira-autotune-") as tmp:
    replay = build(tmp, "replay", [CORE, RULES_SWIFT, R / "tests/host/autotune_replay.swift"])
    if replay:
        if args.bless is not None:
            for name in args.bless:
                exp_path = FIX / (name + ".expect")
                prior = json.loads(exp_path.read_text()) if exp_path.exists() else {"end": {}, "note": ""}
                out = json.loads(subprocess.run([str(replay), "--end", json.dumps(prior["end"])] + uk(prior) + [str(FIX / (name + ".log"))],
                                                capture_output=True, text=True).stdout)
                prior.update({k: out[k] for k in KEYS if k in out})
                if "suggest" not in out: prior.pop("suggest", None)
                exp_path.write_text(json.dumps(prior, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
                print(f"blessed {name}: {out['outcome']}, stage {out['stage']}, matched {out['matched']}, next {out['next']}")
        def replay_fixture(p):
            """The fixture's replays: three chunk sizes, and a normal end for a killed session that crashed (checked below)."""
            exp = json.loads((FIX / (p.stem + ".expect")).read_text())
            runs = {}
            for chunk in (0, 4093, 7):
                r = subprocess.run([str(replay), "--chunk", str(chunk), "--end", json.dumps(exp["end"])] + uk(exp) + [str(p)],
                                   capture_output=True, text=True)
                runs[chunk] = json.loads(r.stdout) if r.returncode == 0 else {"error": r.stderr}
            alt = None
            if exp.get("end", {}).get("killed") and exp["outcome"] in ("crashed", "exited-early") and exp["matched"]:
                r = subprocess.run([str(replay), "--end", "{}"] + uk(exp) + [str(p)], capture_output=True, text=True)
                alt = json.loads(r.stdout)
            return exp, runs, alt

        # Build 663 (owner 2026-11-15, faster builds): the replays run AUTOTUNE_JOBS at a time (default 4), each its own process;
        # the checks below read them in the fixtures' order, so the output is the serial run's.
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, int(os.environ.get("AUTOTUNE_JOBS", "4")))) as pool:
            replayed = list(pool.map(replay_fixture, logs))
        for p, (exp, runs, alt) in zip(logs, replayed):
            got = runs[0]
            same = all(runs[c].get(k) == got.get(k) for c in (4093, 7) for k in KEYS + ("facts", "monoMissing"))
            diff = {k: (exp.get(k), got.get(k)) for k in KEYS if exp.get(k) != got.get(k)}
            # Wine Mono missing (the game page's hint): only a fixture whose .expect says so may show it.
            if bool(exp.get("monoMissing")) != bool(got.get("monoMissing")):
                diff["monoMissing"] = (bool(exp.get("monoMissing")), bool(got.get("monoMissing")))
            check(f"{p.stem}: {got.get('outcome')}, stage {got.get('stage')}, next {got.get('next') or '-'}",
                  not diff and same, "expected/got: %s; chunk sizes agree: %s" % (diff, same))
            # A crash read from the log alone (the app never came back) reads the same when the
            # session ended normally. A memory kill or a hang exists only on the first path.
            if alt is not None:
                check(f"{p.stem}: a normal end gives the same rules ({alt['outcome']})",
                      alt["outcome"] in ("crashed", "hung", "exited-early") and alt["matched"] == exp["matched"])
        # Modified by BCD 2026-12-16. Private RC2 observations must not
        # identify a failure in the default engine or a newer build.
        for variant in ("primary-window-cage-guard", "host-mapping-under-cage", "wow64-relocated-arena"):
            key = "wine12-" + variant
            text = (FIX / (key + ".log")).read_text()
            for header, other in (("v0.1.1014", "v0.1.1013"), ("v0.1.1014", "v0.1.1015"),
                                  ("[wine12] Wine 12.0-rc2 protocol=993", "[wine] Wine 11.4"),
                                  ("protocol=993", "protocol=994")):
                test = Path(tmp) / "other-engine.log"
                test.write_text(text.replace(header, other))
                other_run = subprocess.check_output([str(replay), str(test)], text=True)
                check(f"{key} excludes {other}", key not in json.loads(other_run)["matched"])
    engine = build(tmp, "engine", [CORE, RULES_SWIFT, R / "tests/host/autotune_engine_checks.swift"])
    if engine:
        r = subprocess.run([str(engine)], capture_output=True, text=True)
        check("the engine checks pass", r.returncode == 0, "\n".join(l for l in r.stdout.splitlines() if not l.startswith("ok"))[-3000:])
    # Porthole port, item 10: the glue calls AutoTuneAsk (AutoTuneAsk.swift), which with its switch absent returns auto-tune's own values.
    glue_exe = build(tmp, "madeira-autotune-glue-check",
                     [GLUE, CORE, RULES_SWIFT, APP / "AutoTuneAsk.swift", R / "tests/host/autotune_glue_stubs.swift",
                      R / "tests/host/autotune_glue_checks.swift"])
    if glue_exe:
        for mode in ("off", "on", "default"):
            t = Path(tmp) / mode
            for d in ("home", "configs", "docs"):
                (t / d).mkdir(parents=True)
            env = dict(os.environ, HOME=str(t / "home"), CFFIXED_USER_HOME=str(t / "home"),
                       AUTOTUNE_TEST_CONFIGS=str(t / "configs"), AUTOTUNE_TEST_DOCS=str(t / "docs"),
                       AUTOTUNE_TEST_LOG=str(t / "docs/bcd-log.txt"),
                       AUTOTUNE_TEST_CRASH=str(FIX / "rift-apart-2026-10-15-23-02-21.log"),
                       AUTOTUNE_TEST_SILENT=str(FIX / "synthetic-silent-end.log"),
                       AUTOTUNE_TEST_INSTALLS=str(FIX / "gta-v-legacy-installs-only-2026-10-21.log"),
                       AUTOTUNE_TEST_INSTALLS_FAILED=str(FIX / "saints-row-the-third-installs-only-2026-10-21.log"))
            extra = {"on": ["-madeira.autotune", "YES"], "off": ["-madeira.autotune", "NO"]}.get(mode, [])
            r = subprocess.run([str(glue_exe), mode] + extra, capture_output=True, text=True, env=env, timeout=300)
            check(f"the app side with auto-tune {mode}", r.returncode == 0,
                  "\n".join(l for l in r.stdout.splitlines() if not l.startswith("ok"))[-3000:] + r.stderr[-1000:])

print("PASS: auto-tune" if ok else "FAILED: auto-tune")
sys.exit(0 if ok else 1)
