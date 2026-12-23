#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Dragooon: the idea and the shape of the parking are willfaust/dxmt pull request #58, commit 3dacbe5b (see
# tools/patch-dxmt-d11-query-park.py); this check is BCD's own.
"""A burst of GetData polls on an event query parks on the queue's event (opt-in, owner's decision 2026-11-25).

env.MADEIRA_D3D11_QUERY_PARK = 1 (exactly "1"): once the polls of one EVENT, TIMESTAMP or TIMESTAMP_DISJOINT query come in a burst, GetData
parks the caller on the command queue's shared event, at most 1 ms, then answers. BCD's logs show games polling 100,000 to 15,000,000 times a
second (42 logs, 21 titles). Without the key not one byte of behaviour changes (the [gpu-perf] line included).
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:2000]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


FILES = ("d3d11/d3d11_query.hpp", "d3d11/d3d11_context_imm.cpp", "dxmt/dxmt_command_queue.hpp", "dxmt/dxmt_command_queue.cpp")
trees = []
for c in (os.environ.get("DXMT_SRC_DIR") or R / "dxmt", R / "build/src/dxmt-d3d11-src"):
    c = pathlib.Path(c)
    if all((c / "src" / f).is_file() for f in FILES):
        trees.append(c)


# ---------------------------------------------------------------- the sources
if not trees:
    print("FAIL: d3d11 query parking: no DXMT source here (DXMT_SRC_DIR, the dxmt submodule or build/src/dxmt-d3d11-src)")
    sys.exit(1)


def read(tree):
    return {f: (tree / "src" / f).read_text() for f in FILES}


for tree in trees:
    with tempfile.TemporaryDirectory(prefix="madeira-d11-park-") as tmp:
        t = pathlib.Path(tmp)
        after = read(tree)
        cpp = after["d3d11/d3d11_context_imm.cpp"]
        hpp = after["d3d11/d3d11_query.hpp"]
        # ------------------------------------------------------------ the code on the host (once, on the first tree)
        if tree != trees[0]:
            continue
        probe = cpp[cpp.index("  void\n  madeiraQueryProbe(ID3D11Asynchronous *query, D3D11_QUERY type, HRESULT &hr) {"):]
        probe = probe[:probe.index("\n  }\n") + 4]
        probe = probe.replace("std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch())\n          .count()", "g_fake_ns")
        park = cpp[cpp.index("  static bool\n  madeiraQueryParkEnabled() {"):cpp.index("  HRESULT\n  STDMETHODCALLTYPE\n  GetData(")]
        park = park.replace("std::chrono::steady_clock::now()", "fake_now()")
        consts = hpp[hpp.index("constexpr size_t kEventStallThreshold = 64;"):hpp.index("struct MTLD3D11EventQuery : public ID3D11Query {")]
        iface = hpp[hpp.index("  virtual uint64_t ShouldBeSignaledAt() const { return 0; }\n"):]
        iface = iface[:iface.index("\n};\n") + 1]
        impl = hpp[hpp.index("  void Issue(uint64_t current_seq_id) override {\n    state = QueryState::Issued;"):]
        impl = impl[:impl.index("\n};\n") + 1]
        harness = r'''
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sstream>
#include <string>
typedef long HRESULT;
typedef unsigned UINT;
#define S_OK 0L
#define S_FALSE 1L
#define D3D11_ASYNC_GETDATA_DONOTFLUSH 1u
enum D3D11_QUERY { D3D11_QUERY_EVENT = 0, D3D11_QUERY_OCCLUSION = 1, D3D11_QUERY_TIMESTAMP = 2, D3D11_QUERY_TIMESTAMP_DISJOINT = 3 };
struct ID3D11Asynchronous { virtual ~ID3D11Asynchronous() {} };
enum class EventState { Pending, Stall, Signaled, Invalid };
enum class QueryState { Undefined, Issued, Signaled };
@CONSTS@
static uint64_t g_fake_ns;
static std::chrono::steady_clock::time_point fake_now() { return std::chrono::steady_clock::time_point(std::chrono::nanoseconds(g_fake_ns)); }
static unsigned g_lines;
template <typename... A> static void warn_line(A... a) { std::ostringstream o; (o << ... << a); printf("%s\n", o.str().c_str()); g_lines++; }
#define WARN(...) warn_line(__VA_ARGS__)
struct MTLD3D11EventQuery : ID3D11Asynchronous {
  virtual void Issue(uint64_t current_seq_id) = 0;
  virtual EventState CheckEventState(uint64_t coherent_seq_id) = 0;
@IFACE@
};
struct FakeQuery : MTLD3D11EventQuery {
@IMPL@
};
struct PerfCounters { std::atomic<uint64_t> polls_event{0}, polls_other{0}, polls_parked{0}, park_ns{0}; };
static PerfCounters g_perf;
struct Stats { unsigned event_stall = 0; };
static uint64_t g_signaled = 40, g_cur_seq = 100, g_cur_event = 50;
static unsigned g_waits, g_flushes;
static uint64_t g_wait_value, g_wait_ms;
static bool g_signal_on_wait;
static uint64_t g_wait_cost_ns = 700000;
struct Event { void waitUntilSignaledValue(uint64_t v, uint64_t ms) { g_waits++; g_wait_value = v; g_wait_ms = ms; g_fake_ns += g_wait_cost_ns; if (g_signal_on_wait) g_signaled = v; } };
struct Queue {
  Stats stats; Event event;
  Stats &CurrentFrameStatistics() { return stats; }
  uint64_t CurrentSeqId() { return g_cur_seq; }
  uint64_t SignaledEventSeqId() { return g_signaled; }
  uint64_t GetCurrentEventSeqId() { return g_cur_event; }
  uint64_t CoherentSeqId() { return 7023; }
};
struct State { bool has_dirty_op_since_last_event = false; };
struct Ctx {
  Queue cmd_queue; State ctx_state; bool promote_flush = false;
  void Flush() { g_flushes++; }
@PARK@
@PROBE@
};
static Ctx ctx;
static FakeQuery q;
static void new_query(uint64_t event, uint64_t chunk) { q.Issue(event); q.SetIssueChunk(chunk); }
static HRESULT poll(uint64_t step_ns, UINT flags = 0) {
  g_fake_ns += step_ns;
  HRESULT hr = S_FALSE;
  if (q.CheckEventState(ctx.cmd_queue.SignaledEventSeqId()) == EventState::Signaled) hr = S_OK;
  if (hr == S_FALSE && ctx.madeiraQueryParkEnabled()) hr = ctx.madeiraParkOnEventQuery(&q, flags);
  return hr;
}
static int eq(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *a == *b; }
int main(int argc, char **argv) {
  const char *scn = argc > 1 ? argv[1] : "";
  g_fake_ns = 1000000000ull;
  if (eq(scn, "burst")) {
    new_query(50, 99);   /* issued in chunk 99, the queue is at chunk 100: committed */
    poll(100000); printf("poll1 waits=%u flushes=%u\n", g_waits, g_flushes);
    poll(100000); printf("poll2 waits=%u\n", g_waits);
    HRESULT hr = poll(100000); printf("poll3 waits=%u value=%llu ms=%llu hr=%ld\n", g_waits, (unsigned long long)g_wait_value, (unsigned long long)g_wait_ms, hr);
    printf("parked-flag=%d then=%d\n", (int)ctx.madeiraParkedPollTaken(), (int)ctx.madeiraParkedPollTaken());
    printf("perf parked=%llu ns=%llu\n", (unsigned long long)g_perf.polls_parked.load(), (unsigned long long)g_perf.park_ns.load());
    hr = poll(100000); printf("poll4 waits=%u (the park took 700 us: a new burst starts)\n", g_waits);
    poll(100000); g_signal_on_wait = true;
    hr = poll(100000); printf("poll6 waits=%u hr=%ld parked-flag=%d\n", g_waits, hr, (int)ctx.madeiraParkedPollTaken());
    return 0;
  }
  if (eq(scn, "signalled")) {
    g_signal_on_wait = true; new_query(50, 99);
    poll(1000); poll(1000); HRESULT hr = poll(1000);
    printf("hr=%ld waits=%u flag=%d\n", hr, g_waits, (int)ctx.madeiraParkedPollTaken());
    return 0;
  }
  if (eq(scn, "gap")) {
    new_query(50, 99);
    for (int i = 0; i < 20; i++) poll(300000);
    printf("waits=%u\n", g_waits);
    return 0;
  }
  if (eq(scn, "uncommitted")) {
    new_query(50, 100);   /* issued in the chunk being recorded: the queue is at chunk 100 */
    for (int i = 0; i < 20; i++) poll(1000);
    printf("waits=%u\n", g_waits);
    g_cur_seq = 101;   /* the chunk is out now */
    poll(1000);
    printf("after-commit waits=%u\n", g_waits);
    return 0;
  }
  if (eq(scn, "flush")) {
    new_query(50, 99);
    poll(1000, 0); poll(1000, 0); poll(1000, 0);
    printf("no-flag flushes=%u stalls=%u\n", g_flushes, ctx.cmd_queue.stats.event_stall);
    g_flushes = 0; ctx.cmd_queue.stats.event_stall = 0;
    UINT f = D3D11_ASYNC_GETDATA_DONOTFLUSH;
    poll(1000, f); poll(1000, f); poll(1000, f);
    printf("donotflush flushes=%u stalls=%u\n", g_flushes, ctx.cmd_queue.stats.event_stall);
    UINT g = 0; g_flushes = 0;
    ctx.madeiraParkOnEventQuery(&q, g);
    printf("flag-after=%u\n", g & D3D11_ASYNC_GETDATA_DONOTFLUSH);
    return 0;
  }
  if (eq(scn, "reissue")) {
    new_query(50, 99);
    poll(1000); poll(1000);
    new_query(51, 99);          /* the game issues the query again */
    poll(1000); poll(1000);
    printf("waits-after-reissue=%u\n", g_waits);
    poll(1000);
    printf("waits=%u value=%llu\n", g_waits, (unsigned long long)g_wait_value);
    return 0;
  }
  if (eq(scn, "defaults")) {   /* a query type that does not override the park hooks never parks */
    struct Plain : MTLD3D11EventQuery { void Issue(uint64_t) override {} EventState CheckEventState(uint64_t) override { return EventState::Pending; } } p;
    p.SetIssueChunk(7);
    printf("default chunk=%llu notepoll=%d\n", (unsigned long long)p.IssueChunk(), (int)p.NotePendingPoll(1));
    return 0;
  }
  if (eq(scn, "env")) { printf("%d\n", ctx.madeiraQueryParkEnabled() ? 1 : 0); return 0; }
  /* the stuck-query probe with parked polls: 1 ms a poll */
  MTLD3D11EventQuery *iq = &q;
  (void)iq;
  FakeQuery ts, ev;
  ts.Issue(8812); ev.Issue(9000);
  auto probe_poll = [&](FakeQuery *qq, D3D11_QUERY type, bool parked, uint64_t step_ns, HRESULT hr) {
    g_fake_ns += step_ns;
    if (parked && hr == S_FALSE) ctx.madeiraParkedFlag() = true;
    ctx.madeiraQueryProbe(qq, type, hr);
    return hr;
  };
  if (eq(scn, "parked-report")) {
    uint64_t n = 0;
    for (; n < 1400; n++) probe_poll(&ts, D3D11_QUERY_TIMESTAMP_DISJOINT, true, 1000000, S_FALSE);
    printf("after-1.4s lines=%u\n", g_lines);
    for (; n < 1600; n++) probe_poll(&ts, D3D11_QUERY_TIMESTAMP_DISJOINT, true, 1000000, S_FALSE);
    printf("after-1.6s lines=%u\n", g_lines);
    return 0;
  }
  if (eq(scn, "parked-watchdog")) {
    HRESULT hr = S_FALSE; uint64_t n = 0;
    for (; n < 2600 && hr == S_FALSE; n++) hr = probe_poll(&ts, D3D11_QUERY_TIMESTAMP_DISJOINT, true, 1000000, S_FALSE);
    printf("ts-forced-after-ms=%llu hr=%ld\n", (unsigned long long)(g_fake_ns - 1000000000ull) / 1000000ull, hr);
    hr = S_FALSE;
    for (n = 0; n < 2600; n++) hr = probe_poll(&ev, D3D11_QUERY_EVENT, true, 1000000, S_FALSE);
    printf("event-after-2.6s hr=%ld\n", hr);
    return 0;
  }
  if (eq(scn, "unparked-old")) {   /* without the flag the old rule: the clock once in 65,536 polls */
    uint64_t n = 0;
    for (; n < 65535; n++) probe_poll(&ts, D3D11_QUERY_TIMESTAMP_DISJOINT, false, 1000000, S_FALSE);   /* 65 s of 1 ms polls that did not park */
    printf("before-65536 lines=%u\n", g_lines);
    probe_poll(&ts, D3D11_QUERY_TIMESTAMP_DISJOINT, false, 1000000, S_FALSE);
    printf("at-65536 lines=%u\n", g_lines);
    return 0;
  }
  return 0;
}
'''
        src = (harness.replace("@CONSTS@", consts).replace("@IFACE@", iface).replace("@IMPL@", impl)
               .replace("@PARK@", park).replace("@PROBE@", probe))
        # the park helpers are static members of the class in the source file; the harness class holds them the same way
        cxx = shutil.which("c++") or shutil.which("clang++")
        (t / "h.cpp").write_text(src)
        b = subprocess.run([cxx, "-std=c++20", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-unused-parameter", "-o", str(t / "h"), str(t / "h.cpp")],
                           capture_output=True, text=True)
        check("the parking code and the probe compile on the host (C++20, -Werror) over a fake clock and command queue", b.returncode == 0, b.stderr[-3000:])
        if b.returncode == 0:
            base_env = {k: v for k, v in os.environ.items() if k not in ("MADEIRA_D3D11_QUERY_PARK", "DXMT_QUERY_TS_WATCHDOG")}
            on = dict(base_env, MADEIRA_D3D11_QUERY_PARK="1")

            def out(scn, env=on):
                return subprocess.run([str(t / "h"), scn], capture_output=True, text=True, env=env).stdout.splitlines()
            L = out("burst")
            check("a one-off poll and a second poll never wait; the third poll of a burst waits on the query's event value for 1 ms",
                  "poll1 waits=0 flushes=1" in L and "poll2 waits=0" in L and "poll3 waits=1 value=50 ms=1 hr=1" in L
                  and L[0] == "[query-park] madeira-bcd: D3D11 event-query parking on (env.MADEIRA_D3D11_QUERY_PARK = 1)", L)
            check("a poll that parked and stayed pending leaves the flag once; the counters count the park",
                  "parked-flag=1 then=0" in L and "perf parked=1 ns=700000" in L, L)
            check("when the value was signalled during the park the answer is S_OK and no flag stays",
                  "poll4 waits=1 (the park took 700 us: a new burst starts)" in L and "poll6 waits=2 hr=0 parked-flag=0" in L, L)
            check("a query that is signalled by the park answers S_OK at the third poll too", out("signalled") == ["hr=0 waits=1 flag=0"] or
                  out("signalled")[-1] == "hr=0 waits=1 flag=0", out("signalled"))
            check("polls 300 us apart (not a burst) never wait", out("gap")[-1] == "waits=0", out("gap"))
            check("a query whose chunk has not been committed never waits; it does once the chunk is out",
                  out("uncommitted")[-2:] == ["waits=0", "after-commit waits=1"], out("uncommitted"))
            check("GetData's flush runs once per poll before the park and DONOTFLUSH is set so the tail does not flush again; with the flag set by the game none",
                  out("flush")[-3:] == ["no-flag flushes=3 stalls=3", "donotflush flushes=0 stalls=0", "flag-after=1"], out("flush"))
            check("issuing the query again starts the burst again", out("reissue")[-2:] == ["waits-after-reissue=0", "waits=1 value=51"], out("reissue"))
            check("a query type without the hooks never parks (interface defaults)", out("defaults")[-1] == "default chunk=0 notepoll=0", out("defaults"))
            res = {}
            for val in (None, "", "0", "1", "11", "true", " 1", "2"):
                env = dict(base_env)
                if val is not None:
                    env["MADEIRA_D3D11_QUERY_PARK"] = val
                res[val] = subprocess.run([str(t / "h"), "env"], capture_output=True, text=True, env=env).stdout.split("\n")[:-1]
            check("unset, empty, 0, 11, true, ' 1' and 2 leave it off and say nothing; exactly 1 turns it on and says so once",
                  all(res[v] == ["0"] for v in (None, "", "0", "11", "true", " 1", "2"))
                  and res["1"] == ["[query-park] madeira-bcd: D3D11 event-query parking on (env.MADEIRA_D3D11_QUERY_PARK = 1)", "1"], res)
            L = out("parked-report", base_env)
            stuck_lines = [x for x in L if x.startswith("[query-stuck]")]
            check("with parked polls of 1 ms the probe says [query-stuck] at 1.5 s, not after 65,536 polls",
                  "after-1.4s lines=0" in L and "after-1.6s lines=1" in L and stuck_lines and re.search(r"for 15\d\d ms", stuck_lines[0]) is not None, L)
            L = out("parked-watchdog", dict(base_env, DXMT_QUERY_TS_WATCHDOG="1"))
            forced = next((x for x in L if x.startswith("ts-forced-after-ms=")), "")
            check("with parked polls the timestamp watchdog answers a timestamp query at 2 s, an EVENT query never",
                  forced.endswith("hr=0") and 2000 <= int(forced.split("=")[1].split()[0]) < 2100 and "event-after-2.6s hr=1" in L, L)
            L = out("unparked-old", base_env)
            check("polls that did not park keep the old rule (the clock is read once in 65,536 polls)",
                  [x for x in L if x.startswith(("before-", "at-"))] == ["before-65536 lines=0", "at-65536 lines=1"]
                  and any(x.startswith("[query-stuck]") and "polls=65536" in x for x in L), L)

print("PASS: d3d11 query parking" if ok else "FAIL: d3d11 query parking")
sys.exit(0 if ok else 1)
