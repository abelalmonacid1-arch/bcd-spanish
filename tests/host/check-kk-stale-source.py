#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A changed KosmicKrisp source is built again.

The Mesa source is the worktree build/src/mesa-kosmickrisp at the commit build/pins.txt names (tools/src.sh); a change to it is a new
commit on the bcd-mesa fork and a new pin.

  1. mk/run.py reads step 2900-kosmickrisp's inputs, among them pin:mesa-kosmickrisp, and the step's key changes when the pinned
     commit changes (the key computed with two different commits), so the step runs again;
  2. tools/src.sh checks out the pinned commit in a worktree that is at another one, and refuses a worktree with local changes;
  3. build-kosmickrisp-bcd.sh builds the tree tools/src.sh gives, and mk/checks.txt runs this check.
"""
import importlib.util
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[2]
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-1500:]) if detail and not cond else ""))
    if not cond:
        failures += 1


spec = importlib.util.spec_from_file_location("mk_run", R / "mk/run.py")
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)
meta = {name: m for name, _, m in run.steps()}.get("kosmickrisp")
check(meta is not None and "pin:mesa-kosmickrisp" in meta["inputs"], "mk/run.py reads pin:mesa-kosmickrisp among the KosmicKrisp step's inputs",
      meta)
if meta is not None:
    script = str(R / "mk/steps/2900-kosmickrisp.sh")
    inputs = [i for i in meta["inputs"] if i.startswith("pin:")]   # the pins only: no command runs here
    real_pin = run.pin
    keys = []
    for commit in ("1" * 40, "2" * 40):
        run.pin = lambda name, commit=commit, real=real_pin: commit if name == "mesa-kosmickrisp" else real(name)
        keys.append(run.key(script, inputs))
    run.pin = real_pin
    check(keys[0] != keys[1], "the step's key changes with the pinned commit of mesa-kosmickrisp", keys)

src = (R / "tools/src.sh").read_text()
check('elif [ "$(git -C "$wt" rev-parse HEAD)" != "$commit" ]; then' in src and 'git -C "$wt" checkout -q --detach "$commit"' in src,
      "tools/src.sh checks out the pinned commit in a worktree that is at another one")
check(src.count("has local changes; commit them to the fork and update build/pins.txt") == 2,
      "...and refuses a worktree with local changes, before and after")
wrap = (R / "build/mesa-ios/build-kosmickrisp-bcd.sh").read_text()
check('SRC="$("$R/tools/src.sh" mesa-kosmickrisp)"' in wrap and 'export KK_MESA_SRC="$SRC"' in wrap,
      "build-kosmickrisp-bcd.sh builds the tree tools/src.sh gives")
wf = (R / "build/obj/build-definition.txt").read_text()
check("python3 tests/host/check-kk-stale-source.py" in wf, "mk/checks.txt runs this check")

print(("PASS" if not failures else "FAILED") + ": a changed KosmicKrisp source is built again")
sys.exit(1 if failures else 0)
