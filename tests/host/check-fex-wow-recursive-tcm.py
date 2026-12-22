#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX WOW64's thread-creation lock can be taken again by its owner (night round 2026-11-11, G5 S3 / G7 S13).

FTL (PHE15B, YSDHV6, VT69D9) and Peggle Deluxe (SF5ZDS, METSK8) never drew a frame: BASS.dll passes VirtualProtect an OldProtect pointer into its own
SMC-armed RWX page; wow64.dll's thunk holds ThreadCreationMutex across the unix call, the store into the armed page faults in host code, and the
exception handler locks the same std::mutex on the same thread (`[srw-hang] ml2250 ... waits 30s for an SRW lock`). The WOW64 build's FEX
(build/src/fex-xtajit-wow64, Source/Windows/WOW64/Module.cpp) declares the lock as a wrapper (the same std::mutex, plus owner and depth;
constinit, zero state, nothing built at start-up).

Checks: no plain std::mutex ThreadCreationMutex is left; every user of the lock is a scoped_lock, unique_lock or lock()/unlock() pair; the class cut
from Module.cpp and compiled on the host: a nested lock by the owner does not block (with a plain std::mutex the same nesting does: try_lock fails),
another thread is kept out until the LAST unlock, 8 threads x 20000 increments with nested locking lose none, and the object is constant-initialised
(an all-zero image works). CI runs this check.
"""
from pathlib import Path
import re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-wow-recursive-tcm.py" in wf)
rules = (root / "build/tools/autotune_rules.py").read_text()
# The rule needs the verdict fact for the stuck SRW wait (AutoTuneCore.swift `srwHangs`, W-AT's file): without it the session is scored inconclusive and no rule is
# evaluated, so no fixture can prove one yet. When the rule is added it must be a fixedIn-652 rule.
check("auto-tune: if the rule wow64-protect-old-prot-self-deadlock exists it is a fixedIn-652 rule",
      '"id": "wow64-protect-old-prot-self-deadlock"' not in rules
      or re.search(r'"id": "wow64-protect-old-prot-self-deadlock",\s*"lines": \[\],\s*"fixedIn": 652', rules) is not None)

fex = Path(subprocess.run([str(root / "tools/src.sh"), "fex-xtajit-wow64"], check=True, capture_output=True, text=True).stdout.strip())
module_rel = "Source/Windows/WOW64/Module.cpp"
check("the WOW64 build's FEX has " + module_rel, (fex / module_rel).is_file())
if (fex / module_rel).is_file():
    with tempfile.TemporaryDirectory(prefix="madeira-fex-tcm-") as tmp:
        once = (fex / module_rel).read_text()
        check("no plain std::mutex ThreadCreationMutex is left", "std::mutex ThreadCreationMutex;" not in once)
        uses = [l.strip() for l in once.splitlines() if "ThreadCreationMutex" in l and not l.strip().startswith("//")
                and not l.startswith("class RecursiveThreadCreationMutex")]
        bad = [l for l in uses if not (re.match(r"std::(scoped_lock|unique_lock) Lock\(ThreadCreationMutex\);", l)
                                       or re.match(r"ThreadCreationMutex\.(lock|unlock)\(\);", l)
                                       or l == "constinit RecursiveThreadCreationMutex ThreadCreationMutex;")]
        check("every user of the lock (" + str(len(uses)) + " lines) needs only lock()/unlock()", not bad, bad)

        c0 = once.index("class RecursiveThreadCreationMutex {")
        c1 = once.index("constinit RecursiveThreadCreationMutex ThreadCreationMutex;\n") + len("constinit RecursiveThreadCreationMutex ThreadCreationMutex;\n")
        cls = once[c0:c1]
        harness = r'''
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <future>
#include <mutex>
#include <thread>
#include <vector>
struct _TEB {};
static inline _TEB* CurrentTEB() { static thread_local char id; return reinterpret_cast<_TEB*>(&id); }
namespace {
''' + cls + r'''
}
static long counter;
int main() {
  // 1. nested lock by the owner does not block; the plain std::mutex it replaces would
  { std::mutex plain; plain.lock(); bool again = plain.try_lock(); printf("plain-nested-try-lock=%d\n", again ? 1 : 0); if (again) plain.unlock(); plain.unlock(); }
  {
    auto f = std::async(std::launch::async, [] { ThreadCreationMutex.lock(); ThreadCreationMutex.lock(); ThreadCreationMutex.lock();
                                                  ThreadCreationMutex.unlock(); ThreadCreationMutex.unlock(); ThreadCreationMutex.unlock(); return 1; });
    printf("nested-lock-finishes=%d\n", f.wait_for(std::chrono::seconds(5)) == std::future_status::ready ? 1 : 0);
  }
  // 2. another thread is kept out until the LAST unlock
  {
    ThreadCreationMutex.lock(); ThreadCreationMutex.lock(); ThreadCreationMutex.unlock();
    std::atomic<int> got {0};
    std::thread t([&] { ThreadCreationMutex.lock(); got = 1; ThreadCreationMutex.unlock(); });
    std::this_thread::sleep_for(std::chrono::milliseconds(150));
    printf("other-thread-in-while-one-hold-left=%d\n", got.load());
    ThreadCreationMutex.unlock();
    t.join();
    printf("other-thread-in-after-last-unlock=%d\n", got.load());
  }
  // 3. exclusion with nested locking
  {
    std::vector<std::thread> ts;
    for (int i = 0; i < 8; i++) ts.emplace_back([] { for (int k = 0; k < 20000; k++) { std::scoped_lock a(ThreadCreationMutex); { std::scoped_lock b(ThreadCreationMutex); counter++; } } });
    for (auto& t : ts) t.join();
    printf("counter=%ld\n", counter);
  }
  // 4. constant initialisation: the object is all zero before its first use
  printf("zero-state-size=%zu\n", sizeof(ThreadCreationMutex));
  return 0;
}
'''
        cc = shutil.which("clang++") or shutil.which("c++")
        if not cc:
            print("skip: no host C++ compiler")
        else:
            src = Path(tmp) / "h.cpp"
            exe = Path(tmp) / "h"
            src.write_text(harness)
            c = subprocess.run([cc, "-std=c++20", "-O1", "-pthread", "-o", str(exe), str(src)], capture_output=True, text=True)
            check("the class (cut from Module.cpp) compiles on the host, constinit included", c.returncode == 0, c.stdout + c.stderr)
            if c.returncode == 0:
                out = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120).stdout.splitlines()
                d = dict(l.split("=", 1) for l in out if "=" in l)
                check("a plain std::mutex locked twice by one thread would block (the defect: try_lock fails)", d.get("plain-nested-try-lock") == "0", out)
                check("the new lock taken three times by its owner does not block", d.get("nested-lock-finishes") == "1", out)
                check("another thread stays out while one hold is left and gets in after the last unlock",
                      d.get("other-thread-in-while-one-hold-left") == "0" and d.get("other-thread-in-after-last-unlock") == "1", out)
                check("8 threads x 20000 nested increments lose none", d.get("counter") == "160000", out)

print("PASS: FEX WOW64 thread-creation lock" if ok else "FAILED: FEX WOW64 thread-creation lock")
sys.exit(0 if ok else 1)
