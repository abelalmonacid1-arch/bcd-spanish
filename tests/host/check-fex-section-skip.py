#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Dragooon: the idea and the shape of the skip are willfaust/FEX pull request #40, commit 71d78809 (see
# tools/patch-fex-ios-section-skip.py); this check is BCD's own.
"""An unmapped section that was never executable takes no code invalidation (opt-in, owner's decision 2026-11-25).

MADEIRA_FEX_SECTION_SKIP=1 (exactly "1") leaves out InvalidateIntervalInternal for a freed section that does not intersect XIntervals
and does not touch a sub-floor image's window under either of its names, and samples its "[iOS-xrem]" line. Without the key not one
byte of behaviour changes.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "tests/host"))
import fex_chain  # noqa: E402

ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:2000]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


FILE = "Source/Windows/Common/InvalidationTracker.cpp"
trees = {kind: fex_chain.source(root, kind) for kind in ("ec", "wow")}
texts = {kind: (trees[kind] / FILE).read_text() for kind in trees}

# ---------------------------------------------------------------- the decision, compiled on the host
def decision_of(b):
    begin = b.index("    // section-skip-v1 decision begin\n") + len("    // section-skip-v1 decision begin\n")
    end = b.index("    // section-skip-v1 decision end\n")
    return b[begin:end]


harness = r'''
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <vector>
struct Interval { uint64_t Offset, End; };
struct FakeXIntervals {
  std::vector<Interval> v;
  bool Intersect(Interval i) const { for (auto& x : v) if (i.Offset < x.End && x.Offset < i.End) return true; return false; }
};
struct FakeLock { void lock() {} void unlock() {} };
struct Win { uint64_t Low, Real, Size; };
static std::vector<Win> g_windows;
extern "C" int IosSubfloorEnum(int Index, uint64_t* Low, uint64_t* Real, uint64_t* Size) {
  if (Index < 0 || (size_t)Index >= g_windows.size()) return 0;
  *Low = g_windows[Index].Low; *Real = g_windows[Index].Real; *Size = g_windows[Index].Size;
  return 1;
}
static FakeXIntervals XIntervals;
static FakeLock IntervalsLock;
static bool decide(uint64_t SectionBase, uint64_t SectionSize) {
  bool SkipInvalidation = false;
  bool Free = true;
  auto SectionSkipEnabled = [] { return true; };
  if (Free && SectionSkipEnabled()) {
@DECISION@
  }
  return SkipInvalidation;
}
int main() {
  struct { const char* name; std::vector<Interval> x; std::vector<Win> w; uint64_t base, size; int want; } t[] = {
    {"never executable, no windows", {}, {}, 0x7000000000, 0x4000, 1},
    {"never executable, other code elsewhere", {{0x1000, 0x2000}}, {}, 0x7000000000, 0x4000, 1},
    {"the whole range is executable", {{0x7000000000, 0x7000004000}}, {}, 0x7000000000, 0x4000, 0},
    {"executable inside the range", {{0x7000001000, 0x7000002000}}, {}, 0x7000000000, 0x4000, 0},
    {"executable across the start", {{0x6fffffe000, 0x7000001000}}, {}, 0x7000000000, 0x4000, 0},
    {"executable across the end", {{0x7000003000, 0x7000006000}}, {}, 0x7000000000, 0x4000, 0},
    {"executable around the range", {{0x6000000000, 0x8000000000}}, {}, 0x7000000000, 0x4000, 0},
    {"executable right behind the range (touching, not overlapping)", {{0x7000004000, 0x7000008000}}, {}, 0x7000000000, 0x4000, 1},
    {"sub-floor window by its low name", {}, {{0x400000, 0x7100000000, 0x200000}}, 0x400000, 0x1000, @LOWWANT@},
    {"sub-floor window by its real name", {}, {{0x400000, 0x7100000000, 0x200000}}, 0x7100010000, 0x1000, @REALWANT@},
    {"sub-floor window, range across its end", {}, {{0x400000, 0x7100000000, 0x200000}}, 0x7100000000 + 0x1ff000, 0x4000, @REALWANT@},
    {"a window elsewhere does not matter", {}, {{0x400000, 0x7100000000, 0x200000}}, 0x7000000000, 0x4000, 1},
    {"a window with no size is ignored", {}, {{0x7000000000, 0x7000000000, 0}}, 0x7000000000, 0x4000, 1},
    {"a second window is looked at", {}, {{0x400000, 0x7100000000, 0x1000}, {0x10000000, 0x7200000000, 0x100000}}, 0x7200001000, 0x1000, @REALWANT@},
  };
  int bad = 0;
  for (auto& c : t) {
    XIntervals.v = c.x; g_windows = c.w;
    int got = decide(c.base, c.size) ? 1 : 0;
    printf("%s %s got %d want %d\n", got == c.want ? "ok  " : "FAIL", c.name, got, c.want);
    bad += got != c.want;
  }
  return bad ? 1 : 0;
}
'''
cxx = shutil.which("c++") or shutil.which("clang++")
with tempfile.TemporaryDirectory(prefix="madeira-fex-section-skip-h-") as tmp:
    t = Path(tmp)
    for label, defs, low, real, kind in (("ARM64EC module (sub-floor windows count)", ["-DFEX_IOS_HOST", "-DARCHITECTURE_arm64ec"], 0, 0, "ec"),
                                         ("WOW64 module (no sub-floor windows)", ["-DFEX_IOS_HOST"], 1, 1, "wow")):
        src = harness.replace("@DECISION@", decision_of(texts[kind])).replace("@LOWWANT@", str(low)).replace("@REALWANT@", str(real))
        (t / "h.cpp").write_text(src)
        b_ = subprocess.run([cxx, "-std=c++20", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter"] + defs + ["-o", str(t / "h"), str(t / "h.cpp")],
                            capture_output=True, text=True)
        check(f"{label}: the decision compiles on the host (C++20, -Werror)", b_.returncode == 0, b_.stderr[-2000:])
        if b_.returncode == 0:
            r = subprocess.run([str(t / "h")], capture_output=True, text=True)
            check(f"{label}: all {r.stdout.count(chr(10))} decision cases", r.returncode == 0 and "FAIL" not in r.stdout, r.stdout)
    # the switch: only the exact value 1
    sw = r'''
#include <cstdio>
#include <cstdlib>
namespace LogMan { namespace Msg { template <typename... A> void EFmt(const char*, A...) { std::puts("[said]"); } } }
@ENABLE@
int main() { std::printf("%d\n", SectionSkipEnabled() ? 1 : 0); }
'''
    enable = texts["ec"][texts["ec"].index("static bool SectionSkipEnabled() {"):]
    enable = enable[:enable.index("\n}\n") + 3]
    sw = sw.replace("@ENABLE@", enable)
    (t / "s.cpp").write_text(sw)
    b_ = subprocess.run([cxx, "-std=c++20", "-O1", "-Wall", "-Wextra", "-Werror", "-o", str(t / "s"), str(t / "s.cpp")], capture_output=True, text=True)
    check("the switch reader compiles on the host", b_.returncode == 0, b_.stderr[-1500:])
    if b_.returncode == 0:
        res = {}
        for val in (None, "", "0", "1", "11", "true", " 1", "2"):
            env = {k: v for k, v in os.environ.items() if k != "MADEIRA_FEX_SECTION_SKIP"}
            if val is not None:
                env["MADEIRA_FEX_SECTION_SKIP"] = val
            res[val] = subprocess.run([str(t / "s")], capture_output=True, text=True, env=env).stdout.split()
        check("unset, empty, 0, 11, true, ' 1' and 2 leave it off and say nothing; exactly 1 turns it on and says so once",
              all(res[v] == ["0"] for v in (None, "", "0", "11", "true", " 1", "2")) and res["1"] == ["[said]", "1"], res)

print("PASS: FEX section-unmap skip" if ok else "FAIL: FEX section-unmap skip")
sys.exit(0 if ok else 1)
