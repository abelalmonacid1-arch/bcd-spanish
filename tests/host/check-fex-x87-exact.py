#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_FEX_X87_EXACT_INT64 = 1 (off unless set): the fast x87 mode keeps the 64-bit integer of FILD m64 for FISTP m64.

BCD runs 32-bit games with FEX's reduced-precision x87 (64-bit doubles). `fild qword [m]; fistp qword [m]` is how 32-bit Visual C++
code reads a 64-bit value atomically, and through a double a value of 2^53 or more loses its low bits: Batman: Arkham City and
Injustice read a lock-free list head that way and fault on the rounded pointer (tests/host/check-x87-int64-diag.py, auto-tune's
x87-int64-roundtrip, which turns the fast mode off for them). Madeira's FEX fork fixes it in the JIT (branch
codex/fex-runtime-consolidation: 16 commits by intraducine, the first a port of the Playport authors' work): the integer is kept
beside the double and returned while the value is unchanged, through blocks, FXSAVE / FNSAVE images and thread contexts.

That work changes what the JIT emits for every 32-bit program and moves the JIT's frame, so in BCD's fork it is behind one switch
and the frame is left alone.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:2500])


KEY = "MADEIRA_FEX_X87_EXACT_INT64"

# --- the FEX tree --------------------------------------------------------------------
cands = ([pathlib.Path(os.environ["FEX_SRC"]).expanduser()] if os.environ.get("FEX_SRC") else []) + [R / "FEX", pathlib.Path("~/madeira-bcd/FEX").expanduser()]
fex = next((c for c in cands if (c / "FEXCore/Source/Utils/FPState.cpp").is_file()
            and "X87ExactInt64" in (c / "FEXCore/Source/Utils/FPState.cpp").read_text()), None)
if fex is None:
    # madeira-bcd (U5 counter-review, finding 1): BCD's FEX pin carries the series since the merge, so a FEX tree WITHOUT it is a
    # wrong pin (a failure); only a checkout with no FEX tree at all (no submodule) skips this part.
    present = [c for c in cands if (c / "FEXCore/Source/Interface/Core/CPUID.cpp").is_file()]
    if present:
        check("the FEX tree carries the x87 series (BCD's pin is the merge's tip)", False, ", ".join(str(c) for c in present))
        sys.exit(1)
    print("SKIP the FEX part: no FEX tree (%s); set FEX_SRC" % ", ".join(str(c) for c in cands))
    sys.exit(0 if ok else 1)
print("FEX tree: %s" % fex)

# the switch
fp = (fex / "FEXCore/Source/Utils/FPState.cpp").read_text()
a = fp.index("bool X87ExactInt64() {")
helper = fp[a:fp.index("\n}\n", a) + 3]
cxx = shutil.which("c++") or shutil.which("clang++")
if cxx:
    with tempfile.TemporaryDirectory() as tmp:
        src = pathlib.Path(tmp) / "t.cpp"
        src.write_text('#include <cstdio>\n#include <cstdlib>\nstatic int g_logs;\n'
                       'namespace LogMan { namespace Msg { template <typename... A> void IFmt(const char*, A...) { g_logs++; } } }\n'
                       + helper + 'int main() { int a = X87ExactInt64(), b = X87ExactInt64(), c = X87ExactInt64(); printf("%d %d %d %d\\n", a, b, c, g_logs); }\n')
        exe = pathlib.Path(tmp) / "t"
        r = subprocess.run([cxx, "-std=c++20", "-O1", "-Wall", "-Werror", "-o", str(exe), str(src)], capture_output=True, text=True)
        check("the switch compiles on the host", r.returncode == 0, r.stderr[-2000:])
        if r.returncode == 0:
            env0 = {k: v for k, v in os.environ.items() if k != KEY}
            for value in (None, "", "0", "11", "true", "2", " 1", "1 ", "yes", "1"):
                env = dict(env0)
                if value is not None:
                    env[KEY] = value
                out = subprocess.run([str(exe)], capture_output=True, text=True, env=env).stdout.split()
                want = ["1", "1", "1", "1"] if value == "1" else ["0", "0", "0", "0"]
                check("key %s: %s" % ("unset" if value is None else repr(value), "on, one line" if value == "1" else "off, no line"), out == want, out)
else:
    print("note: no host C++ compiler; the switch was not run")

# the new code, switch on: the fork's own value-model tests
for t in ("unittests/host/check-x87-provenance.py", "unittests/host/check-x87-state-save.py"):
    if (fex / t).is_file() and cxx:
        r = subprocess.run([sys.executable, str(fex / t)], capture_output=True, text=True)
        check("switch on: the fork's %s passes on the production statements" % t.split("/")[-1], r.returncode == 0, (r.stdout + r.stderr)[-1500:])
    else:
        check("the fork's %s is there" % t, (fex / t).is_file())

sys.exit(0 if ok else 1)
