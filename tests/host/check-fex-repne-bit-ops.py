#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""REPNE/REP-prefixed BSF/BSR/BTC/MOVSX/CMOVcc decode like the unprefixed forms (night round 2026-11-11, G2 S9).

Blur (43HNJX, 32-bit, build 634): the obfuscated start-up stub executes `f2 0f bc ee` (BSF with a redundant REPNE prefix, which an x86 processor ignores);
FEX's REPNE table marked 0F BB..BF invalid: `Invalid instruction in entry block: 136C70B`, `[entry-fail] ... invalid instruction (hlt thunk)`, exit code 0xc000001d.

Checks the SecondaryTables.cpp of both modules' FEX sources (build/src/fex-xtajit64 and build/src/fex-xtajit-wow64, or FEX_SRC for one tree; that part is
skipped without them): the REPNE table has 0F BB, 0F BE..BF and CMOVcc 0F 40..4F as TYPE_COPY_OTHER, keeps BSF / BSR at 0F BC..BD and JMPE (0F B8) invalid;
the REP table has 0F BB, 0F BE..BF and 0F 40..4F as TYPE_COPY_OTHER and POPCNT, TZCNT and LZCNT as they are; auto-tune's rule; CI runs this check.
"""
from pathlib import Path
import os, re, sys

root = Path(__file__).resolve().parents[2]

ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


MARK = "repne-bit-ops-v1 madeira-bcd"
FILE = "FEXCore/Source/Interface/Core/X86Tables/SecondaryTables.cpp"
wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-repne-bit-ops.py" in wf)
rules = (root / "build/tools/autotune_rules.py").read_text()
check("auto-tune names the fix (x86-repne-bsf-invalid, fixedIn 652)", re.search(r'"id": "x86-repne-bsf-invalid",\s*"lines": \[\],\s*"fixedIn": 652', rules) is not None)

trees = [Path(os.environ["FEX_SRC"])] if os.environ.get("FEX_SRC") else [root / "build/src/fex-xtajit64", root / "build/src/fex-xtajit-wow64"]


def table_entries(text, start, end):
    a = text.index(start)
    b = text.index(end, a)
    out = {}
    for m in re.finditer(r'\{0x([0-9A-Fa-f]+), (\d+),\s+X86InstInfo\{"([A-Za-z0-9]*)",\s+(TYPE_[A-Z_]+)', text[a:b]):
        out[(int(m.group(1), 16), int(m.group(2)))] = (m.group(3), m.group(4))
    return out


REP = ("constexpr std::array<X86InstInfo, MAX_REP_MOD_TABLE_SIZE> RepModOps = []() consteval {", "GenerateTableWithCopy(Table.data(), RepModOpTable,")
REPNE = ("constexpr std::array<X86InstInfo, MAX_REPNE_MOD_TABLE_SIZE> RepNEModOps = []() consteval {", "GenerateTableWithCopy(Table.data(), RepNEModOpTable,")

for fex in trees:
    if not (fex / FILE).is_file():
        print("skip: no FEX tree at " + str(fex) + "; the CI and the Mac run the source part")
        continue
    kind = fex.name
    text = (fex / FILE).read_text()
    check(kind + ": the tables carry the marker", MARK in text)
    na, ra = table_entries(text, *REPNE), table_entries(text, *REP)
    check(kind + ": REPNE table: the prefixed aliases (0F 40..4F, 0F BB, 0F BE..BF) are COPY_OTHER and JMPE stays invalid",
          all(na[k][1] == "TYPE_COPY_OTHER" for k in ((0x40, 16), (0xBB, 1), (0xBE, 2))) and na[(0xB8, 1)][1] == "TYPE_INVALID", na)
    check(kind + ": the FEX 2612 REPNE scans retain their specific decoding",
          na[(0xBC, 1)] == ("BSF", "TYPE_INST") and na[(0xBD, 1)] == ("BSR", "TYPE_INST"), na)
    check(kind + ": REP table: 0F BB, 0F BE..BF and 0F 40..4F are COPY_OTHER; POPCNT, TZCNT and LZCNT are instructions",
          ra[(0xBB, 1)][1] == "TYPE_COPY_OTHER" and ra[(0xBE, 2)][1] == "TYPE_COPY_OTHER" and ra[(0x40, 16)][1] == "TYPE_COPY_OTHER"
          and ra[(0xB8, 1)] == ("POPCNT", "TYPE_INST") and ra[(0xBC, 1)] == ("TZCNT", "TYPE_INST") and ra[(0xBD, 1)] == ("LZCNT", "TYPE_INST"), ra)

print("PASS: FEX REP/REPNE-prefixed bit operations" if ok else "FAILED: FEX REP/REPNE-prefixed bit operations")
sys.exit(0 if ok else 1)
