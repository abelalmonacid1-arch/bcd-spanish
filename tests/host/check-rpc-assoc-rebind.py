#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Host check for the rpcrt4 association rebind in the Wine submodule (build 1006: Mafia II CEG BQZ7HY/CMAKBY/WENFE9).

wine/dlls/rpcrt4/rpc_assoc.c clears a stale assoc_group_id on RPC_S_CALL_FAILED_DNE and sets NewConnection->assoc only after the
bind succeeds; CI runs this check.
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
check("CI runs this check", "python3 tests/host/check-rpc-assoc-rebind.py" in wf)

src = root / "wine/dlls/rpcrt4/rpc_assoc.c"
if not src.is_file():
    print("skip: wine source not at hand")
else:
    once = src.read_text()
    check("clears stale assoc_group_id on RPC_S_CALL_FAILED_DNE and only sets NewConnection->assoc after bind succeeds",
          "madeira-bcd: rpc-assoc-rebind" in once
          and "status == RPC_S_CALL_FAILED_DNE && assoc->assoc_group_id != 0" in once
          and "assoc->assoc_group_id = 0;" in once
          and once.index("NewConnection->assoc = assoc;") < once.index("InterlockedIncrement(&assoc->connection_cnt);")
          and once.index("RpcAssoc_BindConnection(assoc, NewConnection") < once.index("NewConnection->assoc = assoc;"))

print("PASS: rpc-assoc-rebind" if ok else "FAILED: rpc-assoc-rebind")
sys.exit(0 if ok else 1)
