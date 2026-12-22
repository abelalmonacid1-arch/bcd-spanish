#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Modified by BCD 2026-12-22: checks the guard in the wine fork's ARM64EC wrappers.
"""GetThreadContext / SetThreadContext with a NULL CONTEXT answer STATUS_ACCESS_VIOLATION.

Tony Hawk's Pro Skater 1+2 (HSDNPN, NK0SRY build 623; NZECAK build 578) calls GetThreadContext(handle, NULL) in its Demonware lookup.
Windows answers STATUS_ACCESS_VIOLATION; the ARM64EC ntdll.dll's NtGetContextThread wrapper read CONTEXT.ContextFlags itself and the
process ended with exit code 3. The wrappers in the wine fork's dlls/ntdll/signal_arm64ec.c return STATUS_ACCESS_VIOLATION for a
CONTEXT below 64 KB before they read it.

Checks: the guard comes first in NtGetContextThread and NtSetContextThread of the wine submodule and of the ntdll variants in
build/src (when they are there); NtGetContextThread reads context->ContextFlags only after it; the app's ntdll.dll is staged
from a build of the source; auto-tune's fixedIn rule and its fixture; the build runs this check.
"""
from pathlib import Path
import json, re, sys

root = Path(__file__).resolve().parents[2]
ok = True
GUARD = "if ((ULONG_PTR)context < 0x10000) return STATUS_ACCESS_VIOLATION;"


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


def body(src, name):
    m = re.search(r"NTSTATUS SYSCALL_API %s\( HANDLE handle, (const )?CONTEXT \*context \)\n\{\n(.*?)\n\}\n" % name, src, re.S)
    return m.group(2) if m else ""


trees = [root / "wine"] + [p for p in (root / "build/src/wine-pe-ntdll-sync", root / "build/src/wine-pe-ntdll-xsec") if p.is_dir()]
for tree in trees:
    src = (tree / "dlls/ntdll/signal_arm64ec.c").read_text()
    label = tree.relative_to(root)
    get = body(src, "NtGetContextThread")
    first_read = get.find("context->")
    check("%s: NtGetContextThread answers a NULL-class CONTEXT before it reads it" % label,
          GUARD in get and 0 <= get.index(GUARD) < first_read and "= ctx_flags_x64_to_arm( context->ContextFlags ) }" not in get,
          get[:600])
    st = body(src, "NtSetContextThread")
    check("%s: NtSetContextThread answers a NULL-class CONTEXT before context_x64_to_arm" % label,
          GUARD in st and st.index(GUARD) < st.find("context_x64_to_arm("), st[:400])

dll = root / "app/Madeira/arm64ec-windows/ntdll.dll"
built = root / "wine/build-arm64ec/dlls/ntdll/arm64ec-windows/ntdll.dll"
src = root / "wine/dlls/ntdll/signal_arm64ec.c"
if dll.is_file() and built.is_file():
    check("the app's ntdll.dll is staged from a build of the current source",
          dll.stat().st_mtime >= built.stat().st_mtime >= src.stat().st_mtime)

rules = (root / "build/tools/autotune_rules.py").read_text()
r = rules[rules.index('"id": "get-context-thread-null-context"'):] if '"id": "get-context-thread-null-context"' in rules else ""
r = r[:r.index("\n    },")] if r else ""
check("auto-tune knows the crash of the builds before it (fixedIn 626)", '"fixedIn": 626' in r and "hinsn=0xb9403288" in r, r[:300])
exp = root / "tests/fixtures/autotune/thps12-getcontext-null-2026-10-30.expect"
check("the fixture is there and expects the known verdict", exp.is_file() and "get-context-thread-null-context" in json.loads(exp.read_text()).get("matched", []))
wf = (root / "build/obj/build-definition.txt").read_text()
check("the build runs this check", "python3 tests/host/check-ctx-null.py" in wf)
print("PASS: NULL CONTEXT answer" if ok else "FAILED: NULL CONTEXT answer")
sys.exit(0 if ok else 1)
