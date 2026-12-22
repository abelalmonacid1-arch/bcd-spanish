#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Host check of DXMT airconv's unhandled DXBC opcode guard (build 1006: DMC5 00T7G1 opcode 202 FTOD), in dxmt/src/airconv:
an unhandled opcode no longer asserts; it is recorded in shader_info.madeira_unsupported_opcode, read as InstNop, and returned
as an error by SM50Initialize."""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1200]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-dxmt-airconv-unhandled-op.py" in wf)

dxmt = next((d for d in (root / "dxmt/src", Path.home() / "madeira-bcd/dxmt/src") if (d / "airconv/dxbc_instructions.cpp").is_file()), None)
if dxmt is None:
    print("skip: dxmt/src/airconv not at hand")
else:
    rels = (
        "airconv/dxbc_converter.hpp",
        "airconv/dxbc_instructions.cpp",
        "airconv/dxbc_converter_cfg.cpp",
        "airconv/dxbc_converter.cpp",
    )
    snaps = {rel: (dxmt / rel).read_text() for rel in rels}
    check("the guard is in all 4 airconv files",
          all("madeira-bcd: airconv-unhandled-op" in snaps[rel] for rel in rels))
    check("assert(0 && \"unhandled dxbc instruction\") removed and error returned via SM50Initialize",
          'assert(0 && "unhandled dxbc instruction")' not in snaps["airconv/dxbc_instructions.cpp"]
          and "shader_info.madeira_unsupported_opcode" in snaps["airconv/dxbc_instructions.cpp"]
          and "return InstNop{};" in snaps["airconv/dxbc_instructions.cpp"]
          and "if (shader_info.madeira_unsupported_opcode)" in snaps["airconv/dxbc_converter_cfg.cpp"]
          and "if (shader_info->madeira_unsupported_opcode)" in snaps["airconv/dxbc_converter.cpp"])

print("PASS: dxmt-airconv-unhandled-op" if ok else "FAILED: dxmt-airconv-unhandled-op")
sys.exit(0 if ok else 1)
