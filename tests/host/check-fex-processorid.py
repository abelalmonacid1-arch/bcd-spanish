#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX: RDTSCP/RDPID report processor 0 instead of ending the process (round 630, agent G3 S11).

Hearts of Iron IV's dowser.exe (TM3HCY): FEX's ProcessorID op died at translation time ("A <tid> Unsupported") on a host without a CPU
number in TPIDRRO_EL0.

Checks, in MiscOps.cpp of both module sources (build/src/fex-xtajit64 and build/src/fex-xtajit-wow64, build/pins.txt): the assertion is
gone from DEF_OP(ProcessorID) and its Windows branch loads 0 into the result and returns; the TPIDRRO path is still there; CI runs this
check.
"""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1200]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-processorid.py" in wf)

for name in ("fex-xtajit64", "fex-xtajit-wow64"):
    src = (root / "build/src" / name / "FEXCore/Source/Interface/Core/JIT/MiscOps.cpp").read_text()
    fn = src[src.index("DEF_OP(ProcessorID) {"):]
    fn = fn[:fn.index("\n}\n")]
    win = fn[fn.index("#ifdef _WIN32"):fn.index("#else")]
    check(name + ": the Windows branch loads 0 and returns; no assertion is left in the op",
          'ERROR_AND_DIE_FMT("Unsupported")' not in fn and "LoadConstant(ARMEmitter::Size::i32Bit, GetReg(Node), 0);\n    return;" in win)
    check(name + ": the TPIDRRO path is still there", "mrs(GetReg(Node), ARMEmitter::SystemRegister::TPIDRRO_EL0);" in fn)

print("PASS: RDTSCP/RDPID report processor 0" if ok else "FAILED: FEX ProcessorID")
sys.exit(0 if ok else 1)
