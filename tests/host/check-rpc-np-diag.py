#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[rpc-np] logs a failed RPC named-pipe read's status; nothing else changes.

In wine/dlls/rpcrt4/rpc_transport.c (when checked out): the only change is a block on the failure path
that logs at most 16 times; the return value is untouched. The build runs this check.
"""
from pathlib import Path
import sys
root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


src = root / "wine/dlls/rpcrt4/rpc_transport.c"
if src.is_file():
    text = src.read_text()
    check("[rpc-np] is in rpc_transport.c", text.count("[rpc-np] read failed") == 1)
    check("only the failure path logs, at most 16 times, and the return is unchanged",
          "if (status && status != STATUS_BUFFER_OVERFLOW)" in text and "<= 16" in text and
          text.count("return status && status != STATUS_BUFFER_OVERFLOW ? -1 : connection->io_status.Information;") == 1)
else:
    print("SKIP: no wine sources (check out the submodule)")
wf = (root / "build/obj/build-definition.txt").read_text()
check("the build runs this check", "python3 tests/host/check-rpc-np-diag.py" in wf)
print("PASS: rpc np diag" if ok else "FAILED: rpc np diag")
sys.exit(0 if ok else 1)
