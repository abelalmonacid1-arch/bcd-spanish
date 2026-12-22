#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The ARM64EC ntdll's `[rtcs] pre:` argument is not read through a NULL CPU area (night round 2026-11-11, R1 S3b).

A native ARM64 thread of an ARM64EC session has no CPU area; reading the `insim=` argument of the `[rtcs] pre:` ERR in
prepare_exception_arm64ec through it read NULL+0 on the first exception: the "identical redeliveries" storm of KT9K9S, MRX800, tur626's
28 sessions.

Checks: in the wine submodule's dlls/ntdll/signal_arm64ec.c the `[rtcs] pre:` line reads InSimulation only when get_arm64ec_cpu_area()
returns an area, and 0 otherwise; the build runs this check.
"""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


sig = root / "wine/dlls/ntdll/signal_arm64ec.c"
if sig.is_file():
    s = sig.read_text()
    i = s.index('ERR( "[rtcs] pre: code=%08x')
    call = s[i:s.index(");", i) + 2]
    check("the [rtcs] pre: line reads InSimulation only through a CPU area that exists (0 without one)",
          s.count('"[rtcs] pre: ') == 1 and "get_arm64ec_cpu_area() ? get_arm64ec_cpu_area()->InSimulation : 0" in call, call)
else:
    print("SKIP: no wine sources (check out the submodule)")
wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-ntdll-rtcs-null-area.py" in wf)
print("PASS: ntdll [rtcs] pre NULL area" if ok else "FAILED: ntdll [rtcs] pre NULL area")
sys.exit(0 if ok else 1)
