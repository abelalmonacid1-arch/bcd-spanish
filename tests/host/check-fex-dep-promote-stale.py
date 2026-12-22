#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX WOW64: a freed DEP-promoted page is promoted again (night round 2026-11-11, A4 S4).

Need for Speed: Underground (C86TQF, 32-bit, DEP off) died 85 s into the run with `NoExec instruction in entry block` at a committed readable view
(`[noexec-who] ... now: a view ... (VirtualAlloc)`): the page had been promoted under DEP-off, freed and allocated again, and
InvalidationTracker::PromoteDEPRegionLocked found the old DEPPromotedIntervals record and returned without inserting the page into XIntervals.

Checks, in Source/Windows/Common/InvalidationTracker.cpp of the WOW64 module source (build/src/fex-xtajit-wow64, build/pins.txt): the two free paths
remove the range from DEPPromotedIntervals (each under `if (DEPDisabled)`, between RWXIntervals.Remove and ForgetHotSMCPages) and PromoteDEPRegionLocked
trusts a record only while XIntervals still holds the page; a model of the promote / free / re-allocate / promote sequence on the real
FEXCore::IntervalList (the tracker's own container), written as InvalidationTracker.cpp decides it: with the old decisions the second promotion reports
the page not executable (the defect), with the current ones it is executable; a page that is still promoted and executable and a first-time page are
answered as before. auto-tune's rule; CI runs this check.
"""
from pathlib import Path
import re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


MARK = "dep-promote-stale-v1 madeira-bcd"
FILE = "Source/Windows/Common/InvalidationTracker.cpp"
wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-dep-promote-stale.py" in wf)
rules = (root / "build/tools/autotune_rules.py").read_text()
check("auto-tune names the fix (fex-dep-off-stale-promotion, fixedIn 652)",
      re.search(r'"id": "fex-dep-off-stale-promotion",\s*"lines": \[\],\s*"fixedIn": 652', rules) is not None)

fex = root / "build/src/fex-xtajit-wow64"
once = (fex / FILE).read_text()
check("the change is in InvalidationTracker.cpp in three places", once.count(MARK) == 3)
with tempfile.TemporaryDirectory(prefix="madeira-fex-dep-") as tmp:
        for var in ("SectionBase", "AlignedBase"):
            sz = "SectionSize" if var == "SectionBase" else "AlignedSize"
            pat = ("    XIntervals.Remove({%s, %s + %s});\n    RWXIntervals.Remove({%s, %s + %s});\n    if (DEPDisabled) {   // %s: a freed page is no longer \"promoted\"\n"
                   "      DEPPromotedIntervals.Remove({%s, %s + %s});\n    }\n    ForgetHotSMCPages(") % (var, var, sz, var, var, sz, MARK, var, var, sz)
            check("the free path of " + var + " forgets the DEP-promoted record between RWXIntervals.Remove and ForgetHotSMCPages", pat in once)
        check("PromoteDEPRegionLocked trusts a record only while XIntervals still holds the page",
              "if (DEPPromotedIntervals.Query(Address).Enclosed && XIntervals.Query(Address).Enclosed) {\n    return ProtInterval;\n  }" in once)

        # the decisions on the real IntervalList
        il = fex / "FEXCore/include/FEXCore/Utils/IntervalList.h"
        cc = shutil.which("clang++") or shutil.which("c++")
        if not il.is_file() or not cc:
            print("skip: no IntervalList.h or no host C++ compiler")
        else:
            inc = Path(tmp) / "inc"
            (inc / "FEXCore/Utils").mkdir(parents=True)
            (inc / "FEXCore/fextl").mkdir(parents=True)
            shutil.copy(il, inc / "FEXCore/Utils/IntervalList.h")
            (inc / "FEXCore/fextl/vector.h").write_text("#pragma once\n#include <vector>\nnamespace fextl { template<class T> using vector = std::vector<T>; }\n")
            src = Path(tmp) / "m.cpp"
            src.write_text(r'''
#include <FEXCore/Utils/IntervalList.h>
#include <cstdio>
using L = FEXCore::IntervalList<uint64_t>;
struct Tracker {
  L X, RWX, DEP; bool patched;
  // PromoteDEPRegionLocked's decision for a committed, readable, non-executable page (a first promotion or a re-promotion)
  bool Promote(uint64_t page) {
    L::Interval I {page, page + 0x1000};
    bool already = DEP.Query(page).Enclosed && (!patched || X.Query(page).Enclosed);
    if (already) return true;                // returned as "promoted" without touching XIntervals
    X.Insert(I); RWX.Insert(I); DEP.Insert(I);
    return true;
  }
  bool Executable(uint64_t page) { return X.Query(page).Enclosed; }
  // InvalidateAlignedInterval(..., Free = true)
  void Free(uint64_t page) {
    L::Interval I {page, page + 0x1000};
    X.Remove(I); RWX.Remove(I);
    if (patched) DEP.Remove(I);
  }
};
int main() {
  for (int patched = 0; patched < 2; patched++) {
    Tracker t {}; t.patched = patched;
    const uint64_t P = 0x1000000;
    bool first = t.Promote(P) && t.Executable(P);
    bool again = t.Promote(P) && t.Executable(P);            // still promoted and executable: as before
    t.Free(P);
    bool after_free_not_exec = !t.Executable(P);
    t.Promote(P);                                             // allocated again, jumped into
    bool second = t.Executable(P);
    std::printf("patched=%d first=%d still=%d freed-not-exec=%d re-promoted-exec=%d\n", patched, first, again, after_free_not_exec, second);
  }
}
''')
            exe = Path(tmp) / "m"
            c = subprocess.run([cc, "-std=c++20", "-I", str(inc), "-o", str(exe), str(src)], capture_output=True, text=True)
            check("the interval model compiles against the real IntervalList.h", c.returncode == 0, c.stdout + c.stderr)
            if c.returncode == 0:
                out = subprocess.run([str(exe)], capture_output=True, text=True).stdout.splitlines()
                check("OLD decisions: first promotion and an unchanged page work, but a page freed and allocated again stays NOT executable (the defect)",
                      out[0] == "patched=0 first=1 still=1 freed-not-exec=1 re-promoted-exec=0", out)
                check("CURRENT decisions: the same page is executable again; first promotion and an unchanged page are answered as before",
                      out[1] == "patched=1 first=1 still=1 freed-not-exec=1 re-promoted-exec=1", out)


print("PASS: FEX DEP-off stale promotion" if ok else "FAILED: FEX DEP-off stale promotion")
sys.exit(0 if ok else 1)
