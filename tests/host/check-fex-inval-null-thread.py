#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The FEX code-invalidation walk skips a thread state without its caches (round 630, agent O2 S7).

Outlast (Y09766, build 623): ContextImpl::InvalidateThreadCachedCodeRange faulted on a thread whose FrontendDecoder was NULL, with
FEX's CodeInvalidationMutex and the thread mutex held, and the whole process froze.

Checks, in Core.cpp of both FEX variants (build/src/fex-xtajit64 for ARM64EC, build/src/fex-xtajit-wow64 for WOW64): the guard is the
first thing after the mutex assertion and before the decoder's first use, under FEX_IOS_HOST, returns for a NULL thread, decoder or
lookup cache and logs at most 8 lines. Also the auto-tune rule and CI.
"""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


rules = (root / "build/tools/autotune_rules.py").read_text()
check("auto-tune names it fixed in 630", '"id": "fex-inval-null-thread"' in rules)
wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-inval-null-thread.py" in wf)

for variant in ("fex-xtajit64", "fex-xtajit-wow64"):
    core = root / "build/src" / variant / "FEXCore/Source/Interface/Core/Core.cpp"
    if not core.is_file():
        check(variant + ": Core.cpp exists (tools/src.sh " + variant + ")", False, str(core))
        continue
    src = core.read_text()
    fn = src[src.index("void ContextImpl::InvalidateThreadCachedCodeRange("):]
    fn = fn[:fn.index("\n}\n")]
    check(variant + ": the guard follows the mutex assertion and comes before the decoder's first use, under FEX_IOS_HOST",
          "if (!Thread || !Thread->FrontendDecoder || !Thread->LookupCache) {" in fn
          and fn.index("CodeInvalidationMutex needs to be unique_locked here") < fn.index("#ifdef FEX_IOS_HOST")
          < fn.index("if (!Thread || !Thread->FrontendDecoder || !Thread->LookupCache) {") < fn.index("return;")
          < fn.index("#endif") < fn.index("Thread->FrontendDecoder->ResetExecutableRangeCache();")
          and "NullN.fetch_add(1, std::memory_order_relaxed) < 8" in fn)

print("PASS: the code-invalidation walk skips a thread state without its caches" if ok else "FAILED: FEX invalidation-walk guard")
sys.exit(0 if ok else 1)
