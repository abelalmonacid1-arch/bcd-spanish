#!/usr/bin/env python3
"""Video-memory budget-change events for DXMT's DXGI adapter
(env.MADEIRA_DXGI_BUDGET_EVENTS = 1); no Wine runs.

Reads src/dxgi/dxgi_adapter.cpp of the dxmt-dxgi-src worktree
(build/src/dxmt-dxgi-src, or $DXMT_SRC) and checks:
  - with the switch, Register signals the caller's (duplicated) event at once
    and starts one watcher thread, which signals every registered event when
    the budget moves by 32 MB; Unregister closes the duplicate;
    QueryVideoMemoryInfo notes the query after a signal;
  - the helpers, cut from the file and compiled on the host with stubs, behave
    as described.
"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
dxmt = Path(os.environ.get("DXMT_SRC", root / "build/src/dxmt-dxgi-src"))
adapter = dxmt / "src/dxgi/dxgi_adapter.cpp"
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


helpers = ""
if not adapter.exists():
    check("%s is checked out (set DXMT_SRC)" % adapter, False)
else:
    src = adapter.read_text()
    hs = src.index("/* madeira-bcd: video-memory budget events")
    helpers = src[hs:src.index("\n}\n", src.index("static void madeira_budget_queried(", hs)) + 3]

# --- the helpers on the host: register, watcher, query note, unregister ---
prelude = r'''
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <sstream>
#include <string>
#include <utility>
#include <vector>
#include <strings.h>
typedef unsigned DWORD; typedef void *HANDLE; typedef long HRESULT; typedef void *HMODULE; typedef const wchar_t *LPCWSTR;
typedef uint64_t obj_handle_t; typedef DWORD (*LPTHREAD_START_ROUTINE)(void *);
#define WINAPI
#define FALSE 0
#define S_OK 0L
#define E_INVALIDARG ((HRESULT)0x80070057L)
#define DUPLICATE_SAME_ACCESS 2
#define GET_MODULE_HANDLE_EX_FLAG_PIN 1
#define GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS 4
#define STACK_SIZE_PARAM_IS_A_RESERVATION 0x10000
#define _stricmp strcasecmp
struct Stop {};
static std::vector<std::string> log_lines;
static std::vector<HANDLE> set_events, closed;
static int threads, pins, dup_fail, ticks, stop_at;
static uint64_t g_budget = 2304ull << 20, g_usage = 2000ull << 20;
static void (*on_tick)(int);
static const char *env_value = "1";
static DWORD GetEnvironmentVariableA(const char *n, char *v, DWORD sz) {
  if (strcmp(n, "MADEIRA_DXGI_BUDGET_EVENTS") || !env_value) return 0;
  DWORD l = (DWORD)strlen(env_value); if (l >= sz) return l + 1; memcpy(v, env_value, l + 1); return l; }
static HANDLE GetCurrentProcess() { return (HANDLE)-1; }
static int DuplicateHandle(HANDLE, HANDLE src, HANDLE, HANDLE *dst, DWORD, int, DWORD) {
  if (dup_fail) return 0; *dst = (HANDLE)((uintptr_t)src + 0x1000); return 1; }
static int SetEvent(HANDLE h) { set_events.push_back(h); return 1; }
static int CloseHandle(HANDLE h) { closed.push_back(h); return 1; }
static DWORD GetLastError() { return 0; }
static int GetModuleHandleExW(DWORD f, LPCWSTR, HMODULE *m) { if (f & GET_MODULE_HANDLE_EX_FLAG_PIN) pins++; *m = (HMODULE)1; return 1; }
static HANDLE CreateThread(void *, size_t, LPTHREAD_START_ROUTINE, void *, DWORD, DWORD *) { threads++; return (HANDLE)0x77; }
static void Sleep(DWORD) { ++ticks; if (on_tick) on_tick(ticks); if (ticks >= stop_at) throw Stop(); }
namespace WMT { struct Device { obj_handle_t handle = 0; int retained = 0;
  uint64_t recommendedMaxWorkingSetSize() const { return g_budget; } uint64_t currentAllocatedSize() const { return g_usage; }
  void retain() { retained++; } }; }
namespace dxmt {
namespace str { template <typename... A> std::string format(const A &...a) { std::ostringstream o; (o << ... << a); return o.str(); } }
struct Logger { static void info(const std::string &m) { log_lines.push_back(m); } static void warn(const std::string &m) { log_lines.push_back(m); } };
'''
runtime = r'''
} // namespace dxmt
using namespace dxmt;
static int bad;
#define EXPECT(c, what) do { if (!(c)) { printf("FAIL %s\n", what); bad = 1; } } while (0)
static size_t sets_since; static int queried_at = -1, unreg_at = -1, change_at = -1, small_at = -1; static DWORD cookie1;
static void tick(int t) {
  if (t == queried_at) madeira_budget_queried(g_budget, g_usage);
  if (t == change_at) g_budget -= 64ull << 20;
  if (t == small_at) g_budget -= 16ull << 20;
  if (t == unreg_at) madeira_budget_unregister(cookie1);
}
static void run(int n) { ticks = 0; stop_at = n; try { madeira_budget_watch(nullptr); } catch (Stop &) {} }
int main() {
  DWORD c1 = 0, c2 = 0;
  EXPECT(madeira_budget_events_switch(), "switch reads 1");
  EXPECT(madeira_budget_register(0xd1, nullptr, &c1) == E_INVALIDARG, "NULL event refused");
  EXPECT(madeira_budget_register(0xd1, (HANDLE)0x40, &c1) == S_OK && c1 > 0x4d420000, "registered with a cookie");
  EXPECT(set_events.size() == 1 && set_events[0] == (HANDLE)0x1040, "the duplicate is signalled at once");
  EXPECT(threads == 1 && pins == 1, "one watcher, DLL pinned");
  dup_fail = 1;
  EXPECT(madeira_budget_register(0xd1, (HANDLE)0x50, &c2) == S_OK && c2 == c1 + 1, "second registration");
  dup_fail = 0;
  EXPECT(set_events.size() == 2 && set_events[1] == (HANDLE)0x50, "without a duplicate, the caller's handle");
  EXPECT(threads == 1, "still one watcher");
  cookie1 = c1; on_tick = tick;
  /* nobody queried after the registrations: sent again at tick 4 (2 s), then 4 ticks later */
  sets_since = set_events.size(); run(9);
  EXPECT(set_events.size() == sets_since + 4, "unanswered signal repeated every 2 s to both events");
  /* a query answers it: no more repeats while the budget stays */
  queried_at = 10; sets_since = set_events.size(); ticks = 9; stop_at = 20;
  try { for (;;) { madeira_budget_watch(nullptr); } } catch (Stop &) {}
  EXPECT(set_events.size() == sets_since, "answered and unchanged: quiet");
  /* a 16 MB move is not enough; a 64 MB one signals both events */
  queried_at = -1; small_at = 2; change_at = -1; sets_since = set_events.size(); run(3);
  EXPECT(set_events.size() == sets_since, "16 MB: no signal");
  change_at = 1; small_at = -1; sets_since = set_events.size(); run(2);
  EXPECT(set_events.size() == sets_since + 2, "64 MB less: both events signalled");
  EXPECT(!log_lines.empty() && log_lines.back().find("[budget-event] budget 2224 MB (was 2304 MB)") == 0, "the signal is logged");
  /* the game asks: the note names the signals, once */
  size_t lines = log_lines.size();
  madeira_budget_queried(g_budget, g_usage);
  EXPECT(log_lines.size() == lines + 1 && log_lines.back().find("[budget-event] the game asked after 1 signal(s)") == 0, "query noted");
  madeira_budget_queried(g_budget, g_usage);
  EXPECT(log_lines.size() == lines + 1, "a query without a new signal is not noted");
  /* retries stop after 30 in a row without a query */
  change_at = -1; g_budget -= 64ull << 20; run(2);
  sets_since = set_events.size(); run(4 * 40);
  EXPECT(set_events.size() == sets_since + 2 * 30, "at most 30 repeats in a row");
  /* unregister closes our duplicate only; the watcher then signals the other one */
  closed.clear();
  EXPECT(madeira_budget_unregister(c1) && closed.size() == 1 && closed[0] == (HANDLE)0x1040, "unregister closes the duplicate");
  EXPECT(!madeira_budget_unregister(c1), "a cookie unregisters once");
  EXPECT(madeira_budget_unregister(c2) && closed.size() == 1, "the caller's own handle is not closed");
  sets_since = set_events.size(); g_budget -= 64ull << 20; run(2);
  EXPECT(set_events.size() == sets_since, "no events: nothing signalled");
  if (!bad) printf("ok\n");
  return bad;
}
'''
cxx = shutil.which("clang++") or shutil.which("g++")
if not cxx or not helpers:
    print("note: no host C++ compiler or no dxgi_adapter.cpp; runtime checks skipped")
else:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "w.cpp").write_text(prelude + helpers + runtime)
        exe = t / "w"
        r = subprocess.run([cxx, "-std=c++20", "-Wall", "-Wno-unused-function", "-o", str(exe), str(t / "w.cpp")],
                           capture_output=True, text=True)
        if r.returncode:
            print(r.stderr[-3000:])
        out = subprocess.run([str(exe)], capture_output=True, text=True).stdout if exe.exists() else ""
        check("helpers on the host: register, repeat until queried, 32 MB moves, 30-repeat cap, unregister",
              r.returncode == 0 and out.strip() == "ok")
        if out.strip() != "ok":
            print(out[:3000])

print("PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
