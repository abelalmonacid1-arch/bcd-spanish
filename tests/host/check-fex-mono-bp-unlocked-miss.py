#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX ARM64EC: MonoBackpatcherWrite's alias-miss store outside CodeInvalidationMutex (opt-in); no Wine runs.

The bug (round 623, Send Logs 9DEZ8A Kindergarten, 997BBV Mycopunk, XYPY9J Skate Story, build 622; five more of builds 614-622): the helper
holds CodeInvalidationMutex (write) across a store that, on an alias-table miss, goes to a read+execute page and raises an access violation
inside this native function. The exception leaves the function without running the lock's destructor, the mutex stays write-owned by the
thread and the thread's next request waits for itself ("[fexlock] STUCK write-wait ... owner tid == waiting tid").

The change is in FEXCore/Source/Interface/Core/Core.cpp of the ARM64EC module source (build/src/fex-xtajit64, build/pins.txt).
1. The source: the opt-in block (compiled only for iOS, taking the same lock type) sits at the head of MonoBackpatcherWrite, the default
   path below it is the original text; with the build tree there, Core.cpp compiles with the real FEX flags.
2. Behaviour, compiled on the host (the real function text from Core.cpp, the lock/alias/store collaborators replaced by stubs; a real
   SIGSEGV on a read-only page stands for the access violation and siglongjmp for the abandoned native frame):
   - with the env unset (or not "1") a faulting store leaves the mutex LOCKED: the bug, kept as it was;
   - with MADEIRA_MONO_BP_UNLOCKED_MISS=1 it leaves it UNLOCKED, a hit is still stored under the lock, a miss that does not fault is
     stored without the lock, InvalidateGuestCodeRange runs after the store in both, a size other than 4 or 8 still dies.
3. The key is in the settings catalog.

FEX_ROOT=<dir> selects the FEX tree (default: build/src/fex-xtajit64 of the repository).
"""
from pathlib import Path
import os, re, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
fex = Path(os.environ.get("FEX_ROOT") or root / "build/src/fex-xtajit64")
core_path = fex / "FEXCore/Source/Interface/Core/Core.cpp"
MARKER = "mono-bp-unlocked-miss-v1 madeira-bcd"
ok = True


def check(what, cond, extra=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + ("" if cond or not extra else "  -- " + extra))
    ok &= bool(cond)


# ------------------------------------------------------------------ 3. the settings catalog
cat = (root / "build/tools/gen-config-catalog.py").read_text()
check("the key is in the settings catalog", '"env.MADEIRA_MONO_BP_UNLOCKED_MISS"' in cat)

core = core_path.read_text()
# ------------------------------------------------------------------ 1. the source
head = core.index("void ContextImpl::MonoBackpatcherWrite(")
body = core[head:core.index("\n}\n", head)]
block = body[body.index("#ifdef FEX_IOS_HOST\n  if (IosMonoMissUnlocked()"):]
block = block[:block.index("#endif\n") + 7]
check("Core.cpp carries the opt-in", MARKER in core and "IosMonoMissUnlocked()" in core and MARKER in block)
check("the default path is the original text after the new block",
      body.split(block, 1)[1].startswith("  {\n    auto lk = GuardSignalDeferringSection(CTX->CodeInvalidationMutex, Thread);"))
check("the new block is compiled only for iOS and takes the same lock type as the original",
      block.startswith("#ifdef FEX_IOS_HOST") and block.rstrip().endswith("#endif")
      and "GuardSignalDeferringSection(CTX->CodeInvalidationMutex, Thread)" in block)


# ------------------------------------------------------------------ 2b. the real compiler on the real file (when the FEX build tree is there)
ccj = root / "build/obj/fex-xtajit64/compile_commands.json"
if ccj.exists():
    import json, shlex
    entry = [e for e in json.loads(ccj.read_text()) if e["file"].endswith("Interface/Core/Core.cpp")]
    if entry:
        args = shlex.split(entry[0]["command"])
        keep, i = [], 0
        while i < len(args):
            a = args[i]
            if a in ("-o", "-c"):
                i += 2
                continue
            if a.endswith("Core.cpp"):
                i += 1
                continue
            if a == "-MD":
                i += 1
                continue
            if a in ("-MT", "-MF"):
                i += 2
                continue
            keep.append(a)
            i += 1
        cmd = keep + ["-fsyntax-only", "-w", str(core_path)]
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=entry[0]["directory"])
        check("Core.cpp compiles with the real FEX flags (-fsyntax-only, FEX_IOS_HOST, arm64ec)", r.returncode == 0, r.stderr[-1500:])
else:
    print("skip the real-compiler check: %s is not there" % ccj)


# ------------------------------------------------------------------ 2. behaviour
def func_text(text):
    start = text.find("#ifdef FEX_IOS_HOST\n/* " + MARKER.split()[0])
    if start < 0 or start > text.index("void ContextImpl::MonoBackpatcherWrite("):
        start = text.index("void ContextImpl::MonoBackpatcherWrite(")
    return text[start:text.index("void ContextImpl::ConfigureAOTGen(")]


HARNESS = r"""
#include <atomic>
#include <csetjmp>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/mman.h>
#include <unistd.h>
#define FEX_IOS_HOST 1

static int die_called, miss_logs, invalidated;
static sigjmp_buf env_jmp;
#define ERROR_AND_DIE_FMT(...) do { die_called++; siglongjmp(env_jmp, 2); } while (0)
namespace LogMan::Msg { template <class... T> void EFmt(const char*, T&&...) { miss_logs++; } }

struct Mutex { bool locked = false; bool locked_at_store = false; };
struct Guard {
  Mutex& m;
  explicit Guard(Mutex& mm) : m(mm) { m.locked = true; }
  ~Guard() { m.locked = false; }
};
template <class T> inline Guard GuardSignalDeferringSection(Mutex& m, T*) { return Guard(m); }

namespace FEXCore::Core { struct InternalThreadState; struct CpuStateFrame { InternalThreadState* Thread; }; }
namespace FEXCore::Context {
struct SyscallHandlerStub {
  void InvalidateGuestCodeRange(FEXCore::Core::InternalThreadState*, uint64_t, uint64_t);
};
struct Context {};
struct ContextImpl : Context {
  Mutex CodeInvalidationMutex;
  SyscallHandlerStub* SyscallHandler;
  uint64_t GetGuestBase() { return 0; }
  static void MonoBackpatcherWrite(FEXCore::Core::CpuStateFrame* Frame, uint8_t Size, uint64_t Address, uint64_t Value);
};
}
namespace FEXCore::Core { struct InternalThreadState { FEXCore::Context::Context* CTX; }; }
using namespace FEXCore::Context;

static ContextImpl ctx;
static SyscallHandlerStub sys_stub;
static uint64_t hit_base, hit_size, hit_rw;
static bool locked_when_invalidated;
void FEXCore::Context::SyscallHandlerStub::InvalidateGuestCodeRange(FEXCore::Core::InternalThreadState*, uint64_t, uint64_t) {
  invalidated++;
  locked_when_invalidated = ctx.CodeInvalidationMutex.locked;
}
extern "C" uint64_t IosMonoResolveRW(uint64_t a, uint64_t s) {
  if (hit_size && a >= hit_base && a + s <= hit_base + hit_size) return hit_rw + (a - hit_base);
  return 0;
}
extern "C" void ios_fex_mono_count_helper(int) {}

""" + "%FUNC%" + r"""

static void on_segv(int) { siglongjmp(env_jmp, 1); }

static int run_case(const char* name, uint8_t size, uint64_t addr, uint64_t value, bool expect_fault) {
  FEXCore::Core::InternalThreadState th;
  th.CTX = &ctx;
  FEXCore::Core::CpuStateFrame fr{&th};
  ctx.SyscallHandler = &sys_stub;
  ctx.CodeInvalidationMutex.locked = false;
  invalidated = 0; die_called = 0; miss_logs = 0; locked_when_invalidated = false;
  int how = sigsetjmp(env_jmp, 1);
  if (how == 0) {
    ContextImpl::MonoBackpatcherWrite(&fr, size, addr, value);
  }
  printf("%s fault=%d died=%d locked_after=%d invalidated=%d locked_at_invalidate=%d miss_logs=%d\n", name, how == 1, how == 2,
         ctx.CodeInvalidationMutex.locked, invalidated, locked_when_invalidated, miss_logs);
  (void)expect_fault;
  return 0;
}

int main() {
  struct sigaction sa; memset(&sa, 0, sizeof(sa)); sa.sa_handler = on_segv; sigemptyset(&sa.sa_mask);
  sigaction(SIGSEGV, &sa, nullptr); sigaction(SIGBUS, &sa, nullptr);
  const long pg = sysconf(_SC_PAGESIZE);
  uint8_t* ro = (uint8_t*)mmap(nullptr, pg, PROT_READ, MAP_PRIVATE | MAP_ANON, -1, 0);
  uint8_t* rw = (uint8_t*)mmap(nullptr, pg, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
  uint8_t* plain = (uint8_t*)mmap(nullptr, pg, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
  uint8_t* alias = (uint8_t*)mmap(nullptr, pg, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
  (void)rw;
  /* a hit: the guest range [ro, ro+pg) has a writable alias */
  hit_base = (uint64_t)ro; hit_size = pg; hit_rw = (uint64_t)alias;
  run_case("hit8", 8, (uint64_t)ro + 8, 0x1122334455667788ull, false);
  printf("hit8 stored=%llx\n", (unsigned long long)*(uint64_t*)(alias + 8));
  run_case("hit4", 4, (uint64_t)ro + 16, 0xdeadbeefull, false);
  printf("hit4 stored=%x\n", *(uint32_t*)(alias + 16));
  /* a miss whose direct store works */
  hit_size = 0;
  run_case("miss-ok8", 8, (uint64_t)plain + 8, 0xa1a2a3a4a5a6a7a8ull, false);
  printf("miss-ok8 stored=%llx\n", (unsigned long long)*(uint64_t*)(plain + 8));
  /* a miss whose direct store faults (read-only page): the access violation of the logs */
  run_case("miss-fault8", 8, (uint64_t)ro + 8, 1, true);
  run_case("miss-fault4", 4, (uint64_t)ro + 24, 1, true);
  /* a size other than 4 or 8 */
  run_case("size2", 2, (uint64_t)plain + 32, 1, false);
  return 0;
}
"""


def build_and_run(label, text, env_value):
    src = HARNESS.replace("%FUNC%", func_text(text))
    with tempfile.TemporaryDirectory() as t:
        c = Path(t) / "h.cpp"
        c.write_text(src)
        exe = Path(t) / "h"
        r = subprocess.run(["c++", "-std=c++20", "-O0", "-w", str(c), "-o", str(exe)], capture_output=True, text=True)
        check("%s compiles on the host" % label, r.returncode == 0, r.stderr[-1500:])
        if r.returncode:
            return None
        env = {k: v for k, v in os.environ.items() if k != "MADEIRA_MONO_BP_UNLOCKED_MISS"}
        if env_value is not None:
            env["MADEIRA_MONO_BP_UNLOCKED_MISS"] = env_value
        p = subprocess.run([str(exe)], capture_output=True, text=True, env=env)
        out = {}
        for ln in p.stdout.splitlines():
            name, rest = ln.split(" ", 1)
            out.setdefault(name, {}).update(dict(kv.split("=") for kv in rest.split()))
        check("%s runs" % label, p.returncode == 0 and "miss-fault8" in out, (p.stdout + p.stderr)[-800:])
        return out


off = build_and_run("the function, env unset", core, None)
on = build_and_run("the function, MADEIRA_MONO_BP_UNLOCKED_MISS=1", core, "1")
other = build_and_run("the function, MADEIRA_MONO_BP_UNLOCKED_MISS=2", core, "2")
if off and on and other:
    for label, o in (("env unset", off), ("env=2", other)):
        check("%s: a faulting store leaves the mutex locked (the bug, kept as it was)" % label,
              o["miss-fault8"]["fault"] == "1" and o["miss-fault8"]["locked_after"] == "1" and o["miss-fault4"]["locked_after"] == "1")
    check("env=1: a faulting store leaves the mutex unlocked (8 and 4 bytes)",
          on["miss-fault8"]["fault"] == "1" and on["miss-fault8"]["locked_after"] == "0"
          and on["miss-fault4"]["fault"] == "1" and on["miss-fault4"]["locked_after"] == "0")
    check("env=1: no invalidation after the fault (the frame is gone), as in the default",
          on["miss-fault8"]["invalidated"] == "0" and off["miss-fault8"]["invalidated"] == "0")
    for label, o in (("env unset", off), ("env=1", on), ("env=2", other)):
        check("%s: a hit is stored through the alias, then invalidated with the mutex released" % label,
              o["hit8"]["fault"] == "0" and o["hit8"]["invalidated"] == "1" and o["hit8"]["locked_after"] == "0"
              and o["hit8"]["locked_at_invalidate"] == "0" and o["hit4"]["fault"] == "0" and o["hit4"]["invalidated"] == "1")
        check("%s: a miss without a fault is stored and invalidated" % label,
              o["miss-ok8"]["fault"] == "0" and o["miss-ok8"]["invalidated"] == "1" and o["miss-ok8"]["locked_after"] == "0")
        check("%s: a size of 2 still dies" % label, o["size2"]["died"] == "1")
    check("env=1: a miss logs once; the default logs nothing", on["miss-ok8"]["miss_logs"] == "1"
          and off["miss-ok8"]["miss_logs"] == "0" and on["hit8"]["miss_logs"] == "0")
    check("every line of the default and of env=2 agree (nothing but the opt-in differs)", off == other)

sys.exit(0 if ok else 1)
