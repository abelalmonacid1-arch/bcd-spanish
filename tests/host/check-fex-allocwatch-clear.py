#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""AllocWatch::Clear returns at once when nothing is watched (night round 2026-11-11, X1 S6).

GTA V Legacy's child GTA5.exe (ZDWTFF, build 634): the first compile of the child's first thread ended its dead-flag pass with AllocWatch::Clear(), whose
`CurrentThreadId()` is implicit TLS in the ARM64EC module; the thread had no TLS pointer yet (`TEB[0x58]=0x0`): `[fex-fault] pc=libarm64ecfex.dll+0x108244`.
Nothing registers a watch any more (ml621), so the call and its 512-slot scan are dead work.

Checks, on the committed ARM64EC FEX sources (build/src/fex-xtajit64, tests/host/fex_chain.py): Clear() starts with the five-line early return (marker
allocwatch-clear-v1), before CurrentThreadId(); the committed AllocWatch.cpp and the same file without the early return are both compiled on the host with
a stand-in LogMan and driven through the same sequences (watch / clear from the same and from another thread / unwatch / report): the observable state
(the armed flag and the report's census line) is identical after every step. The auto-tune rule; CI runs this check.
"""
from pathlib import Path
import re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fex_chain

ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


MARK = "allocwatch-clear-v1 madeira-bcd"
FILE = "FEXCore/Source/Utils/AllocWatch.cpp"
wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-allocwatch-clear.py" in wf)
rules = (root / "build/tools/autotune_rules.py").read_text()
check("auto-tune names the fix (fex-allocwatch-clear-tls, fixedIn 652)", re.search(r'"id": "fex-allocwatch-clear-tls",\s*"lines": \[\],\s*"fixedIn": 652', rules) is not None)

fex = fex_chain.source(root, "ec")

HARNESS = r'''
#include "Utils/AllocWatch.h"
#include <cstdio>
#include <string>
#include <thread>
extern std::string last_census;
static int dummy[8];
using namespace FEXCore::Utils::AllocWatch;
static void state(const char* tag) {
  ReportAndDisarm("t");    // prints the census, disarms and clears
  std::printf("%s census=%s\n", tag, last_census.c_str());
}
int main() {
  Clear();   // nothing watched
  std::printf("empty armed=%d\n", (int)FEX_AllocWatch_Armed);
  Watch(&dummy[0], 8, 1);
  std::printf("watched armed=%d\n", (int)FEX_AllocWatch_Armed);
  Clear();   // the same thread retires it
  std::printf("cleared-by-owner armed=%d\n", (int)FEX_AllocWatch_Armed);
  Watch(&dummy[2], 8, 2);
  std::thread([] { Clear(); }).join();    // another thread: its Clear() leaves the watch (and the armed flag) alone
  std::printf("cleared-by-other armed=%d\n", (int)FEX_AllocWatch_Armed);
  state("report-live");
  Watch(&dummy[4], 8, 3);
  Unwatch(&dummy[4]);
  Clear();
  std::printf("unwatched armed=%d\n", (int)FEX_AllocWatch_Armed);
  return 0;
}
'''
STUB_LOG = '''#pragma once
#include <string>
#include <cstdint>
namespace LogMan::Msg { void EFmtCapture(const char* fmt, int site_events, int live); }
'''


def run_variant(src_text, tmp, tag):
    d = Path(tmp) / tag
    (d / "FEXCore/Utils").mkdir(parents=True)
    (d / "Utils").mkdir(parents=True)
    # the stand-in LogMan captures the census arguments (events, live_watches)
    (d / "FEXCore/Utils/LogManager.h").write_text('''#pragma once
#include <string>
extern std::string last_census;
namespace LogMan::Msg { template<class S, class A, class B, class C, class D, class E> void EFmt(const S&, const A&, const B& ev, const C& live, const D&, const E&) { last_census = "events=" + std::to_string(ev) + " live=" + std::to_string(live); } }
''')
    (d / "Utils/AllocWatch.h").write_text(Path(fex / "FEXCore/Source/Utils/AllocWatch.h").read_text())
    (d / "AllocWatch.cpp").write_text(src_text.replace('#include "Utils/AllocWatch.h"', '#include "Utils/AllocWatch.h"'))
    (d / "h.cpp").write_text(HARNESS)
    exe = d / "h"
    cc = shutil.which("clang++") or shutil.which("c++")
    c = subprocess.run([cc, "-std=c++20", "-O1", "-pthread", "-I", str(d), "-o", str(exe), str(d / "AllocWatch.cpp"), str(d / "h.cpp"), "-x", "c++", "-"],
                       input="#include <string>\nstd::string last_census;\n", capture_output=True, text=True)
    if c.returncode != 0:
        return None, c.stdout + c.stderr
    return subprocess.run([str(exe)], capture_output=True, text=True, timeout=60).stdout.splitlines(), ""


with tempfile.TemporaryDirectory(prefix="madeira-fex-awc-") as tmp:
    once = (fex / FILE).read_text()
    b = once.splitlines()
    i = b.index("void Clear() {") if "void Clear() {" in b else -1
    check("Clear() starts with the five-line early return (" + MARK + "), right before CurrentThreadId()", i >= 0 and MARK in b[i + 1]
          and b[i + 3].strip() == "if (!FEX_AllocWatch_Armed && LiveWatches.load(std::memory_order_relaxed) == 0) {" and b[i + 4].strip() == "return;"
          and b[i + 5].strip() == "}" and b[i + 6].strip() == "const uint64_t Self = CurrentThreadId();", b[i:i + 7] if i >= 0 else "no Clear()")
    before = "\n".join(b[:i + 1] + b[i + 6:]) + "\n" if i >= 0 else once
    if not (shutil.which("clang++") or shutil.which("c++")):
        print("skip: no host C++ compiler")
    else:
        old, e1 = run_variant(before, tmp, "old")
        new, e2 = run_variant(once, tmp, "new")
        check("AllocWatch.cpp with and without the early return compiles and runs on the host", old is not None and new is not None, e1 + e2)
        if old is not None and new is not None:
            check("the observable state (armed flag, census) is identical after every step: the early return changes nothing that works", old == new and len(new) == 6, (old, new))
            check("sanity: an owner's Clear retires its watch, another thread's does not", "cleared-by-owner armed=0" in new and "cleared-by-other armed=1" in new, new)

print("PASS: FEX AllocWatch::Clear" if ok else "FAILED: FEX AllocWatch::Clear")
sys.exit(0 if ok else 1)
