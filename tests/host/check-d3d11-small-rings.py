#!/usr/bin/env python3
"""Small staging rings in d3d11-src.dll (env.DXMT_SMALL_RINGS); no Wine runs."""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
dxmt = Path(os.environ.get("DXMT_SRC", root / "build/src/dxmt-d3d11-src"))
core = dxmt / "src/dxmt"
header = core / "dxmt_ring_bump_allocator.hpp"
MB = 1 << 20
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


def compile_and_run(cxx, src, incdir, cases, tmp, name):
    """Build src once, run it per case (env, exe); returns {case index: stdout} or None."""
    exe = tmp / name
    r = subprocess.run([cxx, "-std=c++20", "-Wall", "-Wextra", "-Wno-unused-parameter",
                        "-Wno-missing-field-initializers", "-Werror", "-I%s" % incdir, "-o", str(exe), str(src)],
                       capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-3000:])
        return None
    outs = {}
    for i, (value, prog) in enumerate(cases):
        env = {k: v for k, v in os.environ.items() if k not in ("DXMT_SMALL_RINGS", "DXMT_RING_OVERSIZE_REUSE")}
        if value is not None:
            env["DXMT_SMALL_RINGS"] = value
        env["HARNESS_EXE"] = prog
        p = subprocess.run([str(exe)], capture_output=True, text=True, env=env)
        outs[i] = p.stdout if p.returncode == 0 else "exit %d\n%s" % (p.returncode, p.stdout + p.stderr)
    return outs


def helpers(text):
    """The selector: from kStagingBlockLifetime to the end of madeiraRingBlockSize()."""
    a = text.index("constexpr size_t kStagingBlockLifetime = 300;\n")
    b = text.index("\n}\n", text.index("madeiraRingBlockSize(size_t natural) {")) + 3
    return text[a:b]


cxx = shutil.which("clang++") or shutil.which("g++")

# (DXMT_SMALL_RINGS, program, small rings expected)
CASES = [
    (None, "Launcher.exe", False),
    ("", "Launcher.exe", False),
    ("0", "Launcher.exe", False),
    ("Launcher.exe;SocialClubHelper.exe", "SocialClubHelper.exe", True),
    ("Launcher.exe;SocialClubHelper.exe", "Launcher.exe", True),
    ("Launcher.exe;SocialClubHelper.exe", "RDR2.exe", False),
    ("Launcher.exe;SocialClubHelper.exe", "GTA5_Enhanced.exe", False),
    ("launcher.EXE", "Launcher.exe", True),
    (" Launcher.exe , SocialClubHelper.exe ", "SocialClubHelper.exe", True),
    ("Launcher.exe;", "Launcher.exe", True),
    (";;", "Launcher.exe", False),
    ("Launcher.exe", "MyLauncher.exe", False),
    ("Launcher", "Launcher.exe", False),
    ("1", "GTA5_Enhanced.exe", True),
    ("*", "dockhost.exe", True),
]

# --- 1. the selector, from the header's helpers ---
SEL = r'''
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <sstream>
#include <string>
#include <vector>
namespace dxmt {
std::map<std::string, int> g_reads;
std::vector<std::string> g_log;
namespace env {
std::string getEnvVar(const char *name) { g_reads[name]++; const char *v = std::getenv(name); return v ? v : ""; }
std::string getExeName() { const char *v = std::getenv("HARNESS_EXE"); return v ? v : "harness.exe"; }
}
namespace str {
template <typename... T> std::string format(const T &...a) { std::ostringstream s; (s << ... << a); return s.str(); }
}
struct Logger { static void warn(const std::string &m) { g_log.push_back(m); } };
}
#define WARN(...) Logger::warn(str::format(__VA_ARGS__))
namespace dxmt {
@HELPERS@
} // namespace dxmt
using namespace dxmt;
int main() {
  const size_t MB = size_t(1) << 20;
  const size_t sizes[] = {2 * MB, 4 * MB, 32 * MB, 32 * MB, 5 * MB};
  const char *names[] = {"deferred", "argbuf", "staging", "upload", "odd"};
  for (int i = 0; i < 5; i++) {
    const size_t got = madeiraRingBlockSize(sizes[i]);   /* before the read count (argument order) */
    printf("%s=%zu reads=%d\n", names[i], got, g_reads["DXMT_SMALL_RINGS"]);
  }
  printf("kStagingBlockLifetime=%zu\n", kStagingBlockLifetime);
  for (auto &l : g_log)
    printf("log=%s\n", l.c_str());
  return 0;
}
'''
if not header.exists():
    print("note: %s not checked out (set DXMT_SRC); selector checks skipped" % header)
elif not cxx:
    print("note: no host C++ compiler; selector checks skipped")
else:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "sel.cpp").write_text(SEL.replace("@HELPERS@", helpers(header.read_text())))
        outs = compile_and_run(cxx, t / "sel.cpp", t, [(v, p) for v, p, _ in CASES], t, "sel")
        check("selector compiles on the host (-Wall -Wextra -Werror)", outs is not None)
        for i, (value, prog, on) in enumerate(CASES if outs else []):
            small = 4 * MB if on else 32 * MB
            want = ["deferred=%d reads=0" % (2 * MB), "argbuf=%d reads=0" % (4 * MB),
                    "staging=%d reads=1" % small, "upload=%d reads=1" % small,
                    "odd=%d reads=1" % (4 * MB if on else 5 * MB), "kStagingBlockLifetime=300"]
            if on:
                want.append("log=[small-rings] madeira-bcd: %s uses 4 MB staging and upload ring blocks "
                            "(DXMT_SMALL_RINGS)" % prog)
            check("selector DXMT_SMALL_RINGS=%r in %s: %s" % (value, prog, "4 MB blocks" if on else "as upstream"),
                  outs[i].split("\n")[:-1] == want)
            if outs[i].split("\n")[:-1] != want:
                print(outs[i])

# --- 2. the ring in the dxmt sources ---
STUBS = {
    "Metal.hpp": r'''#pragma once
#include <cstddef>
#include <cstdint>
typedef uint64_t WMTResourceOptions;
struct WMTMemoryPointer { void *ptr = nullptr; void set(void *p) { ptr = p; } };
struct WMTBufferInfo { uint64_t length = 0; WMTResourceOptions options = 0; WMTMemoryPointer memory; uint64_t gpu_address = 0; };
namespace WMT {
struct Buffer {};
template <typename T> class Reference {
public:
  Reference() = default;
  Reference(std::nullptr_t) {}
  explicit Reference(T *p) : p_(p) {}
  Reference(const Reference &) = delete;
  Reference(Reference &&o) : p_(o.p_) { o.p_ = nullptr; }
  Reference &operator=(Reference &&o) { delete p_; p_ = o.p_; o.p_ = nullptr; return *this; }
  Reference &operator=(std::nullptr_t) { delete p_; p_ = nullptr; return *this; }
  ~Reference() { delete p_; }
private:
  T *p_ = nullptr;
};
struct Device {
  Reference<Buffer> newBuffer(WMTBufferInfo &info) { info.gpu_address = 0x1000; return Reference<Buffer>(new Buffer()); }
};
}
''',
    "log/log.hpp": r'''#pragma once
#include <sstream>
#include <string>
#include <vector>
namespace dxmt {
inline std::vector<std::string> &harness_log() { static std::vector<std::string> v; return v; }
namespace str {
template <typename... T> std::string format(const T &...a) { std::ostringstream s; (s << ... << a); return s.str(); }
}
struct Logger {
  static void info(const std::string &m) { harness_log().push_back(m); }
  static void warn(const std::string &m) { harness_log().push_back(m); }
};
}
#define WARN(...) Logger::warn(str::format(__VA_ARGS__))
''',
    "thread.hpp": r'''#pragma once
#include <cstdint>
#include <mutex>
namespace dxmt {
using mutex = std::mutex;
struct null_mutex { void lock() {} void unlock() {} bool try_lock() { return true; } };
namespace this_thread { inline uint32_t get_id() { return 1; } }
}
''',
    "util_math.hpp": r'''#pragma once
namespace dxmt {
template <typename T, typename U = T> constexpr T align(T what, U to) { return (what + to - 1) & ~(T(to) - 1); }
}
''',
    "util_madeira_switch.hpp": r'''#pragma once
#include <cstdlib>
#include <map>
#include <string>
namespace dxmt {
inline std::map<std::string, int> &harness_reads() { static std::map<std::string, int> m; return m; }
namespace env {
inline std::string getEnvVar(const char *name) { harness_reads()[name]++; const char *v = std::getenv(name); return v ? v : ""; }
inline std::string getExeName() { const char *v = std::getenv("HARNESS_EXE"); return v ? v : "harness.exe"; }
}
constexpr bool kMadeira32BitModule = false;
inline bool madeiraSwitch(const char *name) { const std::string v = env::getEnvVar(name); return v.empty() ? kMadeira32BitModule : v != "0"; }
}
''',
    "dxmt_mem_census.hpp": r'''#pragma once
#include <cstdint>
namespace dxmt {
enum MemOwner { MEMOWN_STAGING_RING = 3, MEMOWN_INIT_UPLOAD = 4 };
inline void mem_census_add(MemOwner, uint64_t) {}
inline void mem_census_sub(MemOwner, uint64_t) {}
}
''',
}
RING = r'''#include "dxmt_ring_bump_allocator.hpp"
#include <cstdio>
#include <string>
#include <vector>
using namespace dxmt;

struct CountingAllocator {
  std::vector<size_t> *sizes;
  class Block {
  public:
    size_t size = 0;
    Block() = default;
    Block(const Block &) = delete;
    Block(Block &&m) : size(m.size) { m.size = 0; }
  };
  Block allocate(size_t n) { sizes->push_back(n); Block b; b.size = n; return b; }
};

static std::string join(const std::vector<size_t> &v) {
  std::string s;
  for (auto n : v)
    s += (s.empty() ? "" : ",") + std::to_string(n);
  return s;
}

int main() {
  const size_t MB = size_t(1) << 20;
  {   // the command queue's staging ring / the upload heap: 32 MB blocks upstream
    std::vector<size_t> sizes;
    RingBumpState<CountingAllocator, kStagingBlockSize> ring(CountingAllocator{&sizes});
    ring.allocate(1, 0, 3 * MB, 16);
    ring.allocate(1, 0, 3 * MB, 16);   // same submission, the GPU behind
    ring.allocate(2, 1, 3 * MB, 16);   // the first block still in flight
    ring.allocate(3, 2, 3 * MB, 16);   // the first block completed: reused
    ring.allocate(3, 2, 6 * MB, 16);   // larger than a small block
    printf("seq=%s\n", join(sizes).c_str());
  }
  {
    std::vector<size_t> sizes;
    RingBumpState<CountingAllocator, kStagingBlockSize> ring(CountingAllocator{&sizes});
    ring.preallocate(2);
    ring.allocate(1, 0, 1024, 16);
    printf("pre=%s\n", join(sizes).c_str());
  }
  {
    std::vector<size_t> sizes;
    RingBumpState<CountingAllocator, kStagingBlockSizeForDeferredContext> ring(CountingAllocator{&sizes});
    ring.allocate(1, 0, 1024, 16);
    printf("deferred=%s\n", join(sizes).c_str());
  }
  {
    std::vector<size_t> sizes;
    RingBumpState<CountingAllocator, 0x400000> ring(CountingAllocator{&sizes});
    ring.allocate(1, 0, 1024, 16);
    printf("argbuf=%s\n", join(sizes).c_str());
  }
  printf("reads=%d\n", harness_reads()["DXMT_SMALL_RINGS"]);
  for (auto &l : harness_log())
    printf("log=%s\n", l.c_str());
  return 0;
}
'''

if not header.exists():
    print("note: %s not checked out (set DXMT_SRC); ring checks skipped" % header)
else:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        if not cxx:
            print("note: no host C++ compiler; ring checks skipped")
        else:
            inc = t / "inc"
            inc.mkdir()
            shutil.copy(header, inc)
            for name, text in STUBS.items():
                (inc / name).parent.mkdir(parents=True, exist_ok=True)
                (inc / name).write_text(text)
            (t / "ring.cpp").write_text(RING)
            outs = compile_and_run(cxx, t / "ring.cpp", inc, [(v, p) for v, p, _ in CASES], t, "ring")
            check("RingBumpState compiles on the host (-Wall -Wextra -Werror)", outs is not None)
            for i, (value, prog, on) in enumerate(CASES if outs else []):
                if on:
                    want = ["seq=%d,%d,%d,%d" % (4 * MB, 4 * MB, 4 * MB, 6 * MB), "pre=%d,%d" % (4 * MB, 4 * MB),
                            "deferred=%d" % (2 * MB), "argbuf=%d" % (4 * MB), "reads=1",
                            "log=[small-rings] madeira-bcd: %s uses 4 MB staging and upload ring blocks "
                            "(DXMT_SMALL_RINGS)" % prog,
                            "log=forced to allocate new block of size %d" % (6 * MB)]
                else:
                    want = ["seq=%d" % (32 * MB), "pre=%d,%d" % (32 * MB, 32 * MB), "deferred=%d" % (2 * MB),
                            "argbuf=%d" % (4 * MB), "reads=1"]
                got = outs[i].split("\n")[:-1]
                check("ring DXMT_SMALL_RINGS=%r in %s: %s" % (value, prog,
                      "4 MB blocks, reused when done, 6 MB upload on its own" if on else "one 32 MB block as upstream"),
                      got == want)
                if got != want:
                    print(outs[i])


print("PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
