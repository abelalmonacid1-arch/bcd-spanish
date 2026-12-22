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

Checks, on Source/Windows/Common/InvalidationTracker.cpp of both FEX variants (build/src/fex-xtajit64 for the ARM64EC module,
build/src/fex-xtajit-wow64 for the WOW64 module):
  1. InvalidateIntervalInternal still runs unless the skip applies; the original [iOS-xrem] via=section line is kept for every other
     case; the sampled line is the first 8 and then every 1024th; the switch is read once and only the exact value 1 turns it on; in the
     WOW64 module the DEP-promotion fix sits next to it and still forgets the freed range once.
  2. The skip's decision, cut from the file and compiled on the host over fake XIntervals, IntervalsLock and sub-floor windows: a
     range that never was executable is skipped; one that intersects XIntervals (inside, across either end, around it) is not; one that
     touches a sub-floor window by its low or its real name is not (ARM64EC module), while the WOW64 module has no such windows; the
     switch off means the block never runs. The switch reader is compiled and run with several values.
  3. InvalidationTracker.cpp compiles for both modules with the owner's flags (compile databases of ~/madeira-bcd/FEX; skipped
     without them).
  4. The overlay in the config catalog (default 0), the CI step, no e-mail address in the files, the credit.
NOT covered: building xtajit64.dll / xtajit.dll, and a run on a device (nothing here shows what a game does with the key on).
"""
from pathlib import Path
import importlib.util
import json
import os
import re
import shlex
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

# ---------------------------------------------------------------- 4. static: CI, credit, catalog
wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-section-skip.py" in wf)
spec_cat = importlib.util.spec_from_file_location("catalog", root / "build/tools/gen-config-catalog.py")
cat = importlib.util.module_from_spec(spec_cat)
_argv = sys.argv
sys.argv = ["gen-config-catalog.py"]
spec_cat.loader.exec_module(cat)
sys.argv = _argv
entry = cat.OVERLAY.get("env.MADEIRA_FEX_SECTION_SKIP", {})
check("the config catalog documents the key: a bool, default off",
      entry.get("kind") == "bool" and entry.get("default") == "0" and "exact value 1" in entry.get("note", ""), entry)
text = texts["ec"] + texts["wow"] + Path(__file__).read_text()
check("the files carry no e-mail address", re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", text) is None)
for kind in trees:
    check(f"{kind}: the credit in the source names Dragooon and the pull request",
          "Dragooon" in texts[kind] and "pull request #40" in texts[kind])
for n in ("THIRD-PARTY-NOTICES.md", "app/Madeira/legal/THIRD-PARTY-NOTICES.md", "app/Madeira/licenses/THIRD-PARTY-NOTICES.txt"):
    t = (root / n).read_text()
    check(f"{n} credits Dragooon for this take", "Dragooon" in t and "willfaust/FEX #40" in t)

# ---------------------------------------------------------------- 1. the committed code
for kind, label in (("ec", "ARM64EC"), ("wow", "WOW64")):
    b = texts[kind]
    check(f"{label}: the file has the section free path", "[iOS-xrem] via=section tracker=" in b)
    fn = b[b.index("InvalidationTracker::InvalidateContainingSectionResult InvalidationTracker::InvalidateContainingSection("):]
    fn = fn[:fn.index("\n}\n")]
    check(f"{label}: InvalidateIntervalInternal still runs unless the skip applies, and only for a Free range with the switch on",
          fn.count("InvalidateIntervalInternal(SectionBase, SectionSize);") == 1
          and "  if (!SkipInvalidation) {\n    InvalidateIntervalInternal(SectionBase, SectionSize);\n  }\n" in fn
          and "  bool SkipInvalidation = false;\n  if (Free && SectionSkipEnabled()) {\n" in fn and fn.count("SkipInvalidation = ") == 2)
    check(f"{label}: the original [iOS-xrem] via=section line is kept for every other case",
          '    } else {\n      LogMan::Msg::EFmt("[iOS-xrem] via=section tracker={} {:#x}-{:#x}", static_cast<void*>(this),\n' in fn)
    check(f"{label}: the sampled line is the first 8 and then every 1024th", "if (N <= 8 || !(N & 1023)) {" in fn and "via=section-data #{}" in fn)
    check(f"{label}: the bookkeeping after the skip's branch (XIntervals, RWXIntervals, hot SMC pages) is there",
          "    XIntervals.Remove({SectionBase, SectionBase + SectionSize});\n    RWXIntervals.Remove({SectionBase, SectionBase + SectionSize});" in fn
          and "ForgetHotSMCPages(SectionBase, SectionBase + SectionSize);" in fn)
    enable = b[b.index("static bool SectionSkipEnabled() {"):]
    enable = enable[:enable.index("\n}\n") + 3]
    check(f"{label}: the switch is read once, and only the exact value 1 turns it on",
          "static const bool Enabled = [] {" in enable and "Env && Env[0] == '1' && !Env[1]" in enable and enable.count("getenv(") == 1)
final = texts["wow"]
check("WOW64: the DEP-promotion fix is there next to the skip and forgets the freed range once",
      "dep-promote-stale-v1 madeira-bcd" in final and final.count("DEPPromotedIntervals.Remove({SectionBase, SectionBase + SectionSize});") == 1)

# ---------------------------------------------------------------- 2. the decision, compiled on the host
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

# ---------------------------------------------------------------- 3. compiles for both modules
mingw = Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin"
for kind, build, label in (("ec", "build-arm64ec", "ARM64EC"), ("wow", "build-wow64", "WOW64")):
    dbp = Path.home() / "madeira-bcd/FEX" / build / "compile_commands.json"
    if not dbp.is_file() or not mingw.is_dir():
        print(f"skip the {label} compile: no {dbp} or no llvm-mingw")
        continue
    entry = next((e for e in json.loads(dbp.read_text()) if e["file"].endswith(FILE)), None)
    if entry is None:
        print(f"skip the {label} compile: no entry for InvalidationTracker.cpp")
        continue
    tree = trees[kind]
    old = str(Path.home() / "madeira-bcd/FEX") + "/"
    args, skip = [], False
    for x in shlex.split(entry["command"]):
        if skip:
            skip = False
            continue
        if x in ("-o", "-MF", "-MQ", "-MT"):
            skip = True
            continue
        if x in ("-c", "-MD") or x.startswith("-fdiagnostics-color") or x == "-fcolor-diagnostics" or x.endswith("InvalidationTracker.cpp"):
            continue
        for d in ("Source", "FEXCore"):   # only the sources move to the worktree; the build directory, External and the rest stay
            x = x.replace(old + d, str(tree / d)) if (x.startswith("-I" + old + d) or x.startswith(old + d)) else x
        args.append(x)
    c = subprocess.run(args + ["-fsyntax-only", "-fno-color-diagnostics", str(tree / FILE)], cwd=entry["directory"], capture_output=True, text=True)
    check(f"{label}: InvalidationTracker.cpp compiles with the owner's flags", c.returncode == 0, c.stderr[-1500:])

print("PASS: FEX section-unmap skip" if ok else "FAIL: FEX section-unmap skip")
sys.exit(0 if ok else 1)
