#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the build steps as mk/run.py reads them, and what mk/check.py puts in build/obj/build-definition.txt.

  1. Every mk/steps/*.sh is NNNN-<name>.sh, the names are unique, and mk/run.py's steps() reads them all.
  2. The header values are ones mk/run.py acts on (failure: stop|warn, resets: later, runs: always).
  3. Every input is one mk/run.py's key() knows: a path that exists, sub:<a submodule path>, pin:<a name in build/pins.txt>,
     env:<VAR>, cmd:<command>. Every pin of build/pins.txt is used by a step.
  4. build/obj/build-definition.txt holds the Makefile, every mk/*.sh, every step and mk/checks.txt.
"""
import importlib.util
from pathlib import Path
import re
import subprocess
import sys

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if (detail and not cond) else ""))
    ok = ok and bool(cond)


spec = importlib.util.spec_from_file_location("mk_run", R / "mk/run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)

# ---------------------------------------------------------------- 1. the step files
files = sorted(p.name for p in (R / "mk/steps").iterdir() if p.name.endswith(".sh"))
check("there are steps", files)
bad = [f for f in files if not re.fullmatch(r"\d{4}-[a-z0-9][a-z0-9-]*\.sh", f)]
check("every step file is NNNN-<name>.sh", not bad, bad)
steps = run.steps()
check("mk/run.py reads every step file", len(steps) == len(files), (len(steps), len(files)))
names = [s[0] for s in steps]
dups = sorted({n for n in names if names.count(n) > 1})
check("the step names are unique", not dups, dups)

# ---------------------------------------------------------------- 2. header values
allowed = {"failure": ("stop", "warn"), "resets": ("", "later"), "runs": ("", "always")}
bad = [(n, k, meta[k]) for n, _, meta in steps for k, vals in allowed.items() if meta[k] not in vals]
check("failure, resets and runs take values mk/run.py acts on", not bad, bad)

# ---------------------------------------------------------------- 3. inputs
pins = [l.split() for l in (R / "build/pins.txt").read_text().splitlines() if l.split() and not l.startswith("#")]
check("every line of build/pins.txt is <name> <repository> <commit>",
      all(len(p) == 3 and re.fullmatch(r"[0-9a-f]{40}", p[2]) for p in pins), [p for p in pins if len(p) != 3])
pin_names = {p[0] for p in pins}
subs = set(subprocess.run(["git", "-C", str(R), "config", "-f", ".gitmodules", "--get-regexp", r"\.path$"],
                          capture_output=True, text=True).stdout.split()[1::2])
check(".gitmodules names the submodules", subs)
bad, used = [], set()
for n, _, meta in steps:
    for i in meta["inputs"]:
        kind, sep, arg = i.partition(":")
        if not sep:
            kind, arg = "path", i
        if kind == "path":
            good = (R / arg).exists()
        elif kind == "sub":
            good = arg in subs
        elif kind == "pin":
            good = arg in pin_names
            used.add(arg)
        else:
            good = kind in ("env", "cmd") and arg != ""
        if not good:
            bad.append((n, i))
check("every input is a path that exists, a submodule, a pin of build/pins.txt, env:<VAR> or cmd:<command>", not bad, bad)
check("every pin of build/pins.txt is an input of a step", pin_names <= used, sorted(pin_names - used))

# ---------------------------------------------------------------- 4. build-definition.txt
definition = (R / "build/obj/build-definition.txt").read_text()
parts = set(re.findall(r"^# == (\S+)$", definition, re.M))
want = {"Makefile", "mk/checks.txt"} | {"mk/" + p.name for p in (R / "mk").glob("*.sh")} | {"mk/steps/" + f for f in files}
check("build-definition.txt holds the Makefile, every mk/*.sh, every step and mk/checks.txt", want <= parts, sorted(want - parts))
check("mk/checks.txt runs this check", "python3 tests/host/check-mk-steps.py" in definition)

sys.exit(0 if ok else 1)
