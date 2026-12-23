#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A pooled buffer that cannot be allocated is reclaimed and retried, then refused (night round 2026-11-11, X1 S2).

The FEX address band is full in 8HCFEP (GTA V Enhanced), KNQGPQ (Arctic Drive), EQWQ67 (NTE), Q7XZ5F (Dominus Gladiatus), N1MBVQ (RDR2): VirtualAlloc
returns NULL, IntrusivePooledAllocator registered a MemoryBuffer with Ptr == NULL and IREmitter::ResetWorkingList wrote the invalid-node header at
NULL+0x800010 (`[fex-fault] pc=libarm64ecfex.dll+0xf59f0 ... fault-addr=0x800010`) while FEX's read lock was held, so every other thread wedged.
"""
from pathlib import Path
import re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fex_chain

ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1800]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


POOL = "FEXCore/include/FEXCore/Utils/ThreadPoolAllocator.h"

STUBS = {
    "FEXCore/Utils/Allocator.h": r'''
#pragma once
#include <cstddef>
#include <cstdint>
namespace FEXCore::Allocator {
struct FEXAllocOperators {};
enum class ProtectOptions { None };
void* VirtualAlloc(size_t Size, bool Execute = false, bool Commit = true);
void VirtualFree(void* Ptr, size_t Size);
void VirtualName(const char* Name, void* Ptr, size_t Size);
bool VirtualProtect(void* Ptr, size_t Size, ProtectOptions O);
void* malloc(size_t);
void free(void*);
}
''',
    "FEXCore/Utils/LogManager.h": '#pragma once\n#include <cstdio>\nnamespace LogMan::Msg { template<class... A> void EFmt(const char*, A&&...) {} }\n#define LOGMAN_THROW_A_FMT(cond, ...) ((void)0)\n',
    "FEXCore/Utils/MathUtils.h": '#pragma once\n#include <cstdint>\ntemplate<class T> constexpr T AlignDown(T v, uint64_t a) { return v & ~(T)(a - 1); }\n',
    "FEXCore/Utils/TypeDefines.h": '#pragma once\nnamespace FEXCore::Utils { constexpr unsigned FEX_PAGE_SIZE = 4096; }\n',
    "FEXCore/fextl/list.h": '#pragma once\n#include <list>\nnamespace fextl { template<class T> using list = std::list<T>; }\n',
}

HARNESS = r'''
#include <FEXCore/Utils/ThreadPoolAllocator.h>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
#include <thread>
#include <vector>
using namespace FEXCore::Utils;
static std::mutex M;
static size_t used, limit = ~size_t(0);
static std::map<void*, size_t> live;
static int free_null_calls;
namespace FEXCore::Allocator {
void* VirtualAlloc(size_t Size, bool, bool) { std::lock_guard g(M); if (used + Size > limit) return nullptr; void* p = std::malloc(Size); std::memset(p, 0xAA, Size > 4096 ? 4096 : Size); used += Size; live[p] = Size; return p; }
void VirtualFree(void* Ptr, size_t Size) { std::lock_guard g(M); if (!Ptr) { free_null_calls++; return; } auto it = live.find(Ptr); if (it == live.end()) { std::printf("BAD FREE %p\n", Ptr); std::abort(); }
  std::memset(Ptr, 0xDD, it->second > 4096 ? 4096 : it->second); used -= it->second; live.erase(it); std::free(Ptr); }
void VirtualName(const char*, void*, size_t) {}
bool VirtualProtect(void*, size_t, ProtectOptions) { return true; }
void* malloc(size_t n) { return std::malloc(n); }
void free(void* p) { std::free(p); }
}
using Client = PoolBufferWithTimedRetirement<uint8_t*, 5000, 500>;
static const size_t MB = 1024 * 1024;
int main() {
  setvbuf(stdout, nullptr, _IONBF, 0);
  {   // (1) idle (disowned) buffers are taken back when the arena is full
    PooledAllocatorVirtual Pool {"t"};
    limit = 64 * MB; used = 0;
    std::vector<Client*> idle;
    for (int i = 0; i < 4; i++) { auto* c = new Client(Pool, 16 * MB); c->ReownOrClaimBuffer(); c->DelayedDisownBuffer(); c->ReownOrClaimBuffer(); c->DelayedDisownBuffer(); idle.push_back(c); }
    Client big(Pool, 32 * MB);
    uint8_t* p = big.ReownOrClaimBuffer();
    std::printf("reclaim-claim-ok=%d\n", p != nullptr);
    if (p) { std::memset(p, 1, 32 * MB); big.DelayedDisownBuffer(); }
    for (auto* c : idle) delete c;
  }
  {   // (2) every buffer owned: refused cleanly, retried once an owner disowns
    PooledAllocatorVirtual Pool {"t"};
    limit = 64 * MB; used = 0; free_null_calls = 0;
    std::vector<Client*> owners;
    for (int i = 0; i < 4; i++) { auto* c = new Client(Pool, 16 * MB); c->ReownOrClaimBuffer(); owners.push_back(c); }
    Client late(Pool, 16 * MB);
    uint8_t* p = late.ReownOrClaimBuffer();
    std::printf("all-owned-refused=%d\n", p == nullptr);
    late.DelayedDisownBuffer();   // (3) never claimed: harmless
    std::printf("disown-after-failed-claim-ok=1\n");
    owners[0]->DelayedDisownBuffer(); owners[0]->DelayedDisownBuffer();
    uint8_t* q = late.ReownOrClaimBuffer();
    std::printf("claim-after-owner-disowns=%d\n", q != nullptr);
    if (q) late.DelayedDisownBuffer();
    for (auto* c : owners) delete c;
    std::printf("free-null-calls=%d\n", free_null_calls);
  }
  {   // (4) concurrency: nobody's buffer is reclaimed while it is in use
    PooledAllocatorVirtual Pool {"t"};
    limit = 48 * MB; used = 0;
    std::atomic<int> bad {0}, refused {0}, served {0};
    std::vector<std::thread> ts;
    for (int t = 0; t < 8; t++) ts.emplace_back([&, t] {
      Client c(Pool, (t % 2 ? 8 : 16) * MB);
      for (int i = 0; i < 3000; i++) {
        uint8_t* p = c.ReownOrClaimBuffer();
        if (!p) { refused++; for (volatile int k = 0; k < 200; k = k + 1) {} continue; }
        served++;
        const uint8_t pat = static_cast<uint8_t>(t * 31 + 7);
        std::memset(p, pat, 2048);
        for (volatile int k = 0; k < 4000; k = k + 1) {}
        for (int k = 0; k < 2048; k++) if (p[k] != pat) { bad++; break; }
        c.DelayedDisownBuffer();
      }
    });
    for (auto& t : ts) t.join();
    std::printf("stress bad=%d served=%d refused=%d\n", bad.load(), served.load(), refused.load());
  }
  return 0;
}
'''


def build_and_run(header_text, tmp, tag):
    inc = Path(tmp) / (tag + "-inc")
    for rel, text in STUBS.items():
        (inc / rel).parent.mkdir(parents=True, exist_ok=True)
        (inc / rel).write_text(text)
    (inc / "FEXCore/Utils").mkdir(parents=True, exist_ok=True)
    (inc / "FEXCore/Utils/ThreadPoolAllocator.h").write_text(header_text)
    src = Path(tmp) / (tag + ".cpp")
    src.write_text(HARNESS)
    exe = Path(tmp) / tag
    cc = shutil.which("clang++") or shutil.which("c++")
    c = subprocess.run([cc, "-std=c++20", "-O1", "-pthread", "-I", str(inc), "-o", str(exe), str(src)], capture_output=True, text=True)
    if c.returncode != 0:
        return None, c.stdout + c.stderr
    r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
    return r.stdout.splitlines(), r.stdout + r.stderr + ("" if r.returncode == 0 else "\n(exit %d)" % r.returncode)


pool = (fex_chain.source(root, "ec") / POOL).read_text()
cc = shutil.which("clang++") or shutil.which("c++")
if not cc:
    print("skip: no host C++ compiler")
else:
    with tempfile.TemporaryDirectory(prefix="madeira-fex-pool-") as tmp:
        new_out, new_log = build_and_run(pool, tmp, "new")
    check("the committed header compiles against the stand-in allocator", new_out is not None, new_log)
    if new_out:
        d = dict(l.split("=", 1) for l in new_out if "=" in l and not l.startswith("stress"))
        check("(1) a failing allocation takes the idle buffers back and the claim succeeds", d.get("reclaim-claim-ok") == "1", new_out)
        check("(2) with every buffer owned the claim is refused (NULL) and registers no NULL buffer", d.get("all-owned-refused") == "1" and d.get("free-null-calls") == "0", new_out)
        check("(3) DelayedDisownBuffer of a client whose claim failed is harmless", d.get("disown-after-failed-claim-ok") == "1", new_out)
        check("    ...and the next claim succeeds once an owner has disowned", d.get("claim-after-owner-disowns") == "1", new_out)
        st = [l for l in new_out if l.startswith("stress")]
        check("(4) 8 threads claiming, writing, verifying and disowning under a tight limit: no buffer was reclaimed under its user (served some, bad=0)",
              len(st) == 1 and " bad=0 " in st[0] and re.search(r"served=([1-9]\d*)", st[0]) is not None, new_out)

print("PASS: FEX pooled buffers" if ok else "FAILED: FEX pooled buffers")
sys.exit(0 if ok else 1)
