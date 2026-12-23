#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""exec_draw holds the view lists' lock for the encode of the draw (upstream Madeira ml1302, b1386ac),
opt-in d3d12-hold-view-lists = 1; no GPU, no Wine.

While the device has 256 SRV views or fewer (loading screens, any device without a residency set) every draw and
dispatch also declares every resource in the device's SRV and UAV lists resident. The lists are read under list_lock
(shared), but the lock was released before the commands were encoded, while res_Release on another thread takes it
exclusively, removes the resource and releases its Metal objects. D3D12 lets a loader thread free a texture the command
list never uses, so useResource could meet a dead object (Final Fantasy Tactics - The Ivalice Chronicles, AGX's
objc_retain, loading screen). With the switch on, exec_draw reads the lists right before the final encode and leaves that
block with the lock held. The block is cut out of exec_draw and compiled on the host with fakes: the declarations are
chained right after the pipeline command and before the draw command, SRVs then UAVs, without the ones the encoder already
has, 256 at most; the tail moves when the chain was only the pipeline command; the lock is held on exit.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
src = (root / "madeira-d3d12/src/pe/madeira_d3d12.c").read_text()
failures = []


def check(what, cond):
    print(("PASS: " if cond else "FAIL: ") + what)
    if not cond:
        failures.append(what)


def cut(text, a, b):
    i = text.index(a)
    return text[i:text.index(b, i)]


draw = cut(src, "static void exec_draw(struct mad_exec *e, const struct mad_cmd *c) {", "\n}\n")
new_block = cut(draw, "    if (ml1302_hold) {", "    {   /* ml1088: count this draw into the current slot while a query is open.")

# ---- the new block, compiled with fakes
cxx = os.environ.get("CXX") or shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")
if not cxx:
    print("SKIP: no C++ compiler for the behaviour part")
else:
    harness = r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <vector>
#include <set>
#include <utility>
typedef int32_t LONG; typedef uint32_t UINT32; typedef uint64_t obj_handle_t;
struct ptr_t { void *ptr; };
struct wmtcmd_base { uint32_t type; ptr_t next; };
enum { WMTRenderCommandUseResource = 7, WMTRenderCommandSetPSO = 1, WMTRenderCommandDraw = 2 };
enum WMTResourceUsage { WMTResourceUsageRead = 1, WMTResourceUsageWrite = 2 };
enum WMTRenderStages { WMTRenderStageVertex = 1, WMTRenderStageFragment = 2 };
struct wmtcmd_render_useresource : wmtcmd_base { obj_handle_t resource; enum WMTResourceUsage usage; enum WMTRenderStages stages; };
struct wmtcmd_render_setpso : wmtcmd_base {};
struct mad_resource { obj_handle_t texture, buffer; };
struct mad_device { unsigned nsrv, nuav; mad_resource *srv_res[300]; mad_resource *uav_res[300]; int lock_state; int acquires; };
struct mad_exec { obj_handle_t renc; std::set<std::pair<obj_handle_t, int>> seen; };
static volatile LONG g_es_use_n;
static LONG InterlockedExchangeAdd(volatile LONG *p, LONG v) { LONG o = *p; *p += v; return o; }
static void AcquireSRWLockShared(int *l) { (*l)++; }
static bool mad_use_seen(mad_exec *e, obj_handle_t enc, obj_handle_t h, UINT32 usage, UINT32 stages) {
  auto k = std::make_pair(h, (int)usage); if (e->seen.count(k)) return true; e->seen.insert(k); return false;
}
/* the block under test, in a function with the names exec_draw gives it */
static unsigned run(mad_exec *e, mad_device *dev, wmtcmd_render_setpso &c_pso, wmtcmd_base *&tail, wmtcmd_render_useresource *ur, unsigned &nur,
                    unsigned &i, const UINT32 use_stages, bool ml1302_hold, int &ml1302_held) {
''' + new_block.replace("AcquireSRWLockShared(&dev->list_lock)", "AcquireSRWLockShared(&dev->lock_state)") + r'''
  return nur;
}
static int fails = 0;
static void expect(bool c, const char *m) { printf("%s %s\n", c ? "ok  " : "FAIL", m); if (!c) fails++; }
int main() {
  static mad_resource rs[300], us[300];
  for (int i = 0; i < 300; i++) { rs[i].texture = 1000 + i; rs[i].buffer = 0; us[i].texture = 0; us[i].buffer = 5000 + i; }
  {
    mad_device dev{}; dev.nsrv = 3; dev.nuav = 2;
    for (int i = 0; i < 3; i++) dev.srv_res[i] = &rs[i];
    for (int i = 0; i < 2; i++) dev.uav_res[i] = &us[i];
    mad_exec e{}; e.renc = 9;
    wmtcmd_render_setpso c_pso{}; wmtcmd_render_useresource ur[256]{}; unsigned nur = 1, i = 0; int held = 0;
    wmtcmd_base draw{}; draw.type = WMTRenderCommandDraw; c_pso.type = WMTRenderCommandSetPSO; c_pso.next.ptr = &draw;
    wmtcmd_base *tail = &draw;
    ur[0].type = WMTRenderCommandUseResource; ur[0].resource = 77;   /* an entry the draw itself added earlier */
    run(&e, &dev, c_pso, tail, ur, nur, i, WMTRenderStageVertex | WMTRenderStageFragment, true, held);
    std::vector<uint64_t> order; wmtcmd_base *p = (wmtcmd_base *)c_pso.next.ptr; bool ends_at_draw = false;
    for (; p; p = (wmtcmd_base *)p->next.ptr) { if (p == &draw) { ends_at_draw = true; break; } order.push_back(((wmtcmd_render_useresource *)p)->resource); }
    expect(held == 1 && dev.lock_state == 1, "the lock was taken once and is held on exit");
    expect(order.size() == 5 && order[0] == 1000 && order[1] == 1001 && order[2] == 1002 && order[3] == 5000 && order[4] == 5001 && ends_at_draw,
           "the declarations follow the pipeline command, SRVs then UAVs, and the draw command comes last");
    expect(tail == &draw && nur == 6 && g_es_use_n == 5, "the tail stays on the draw; the counter got the 5 entries");
    expect(((wmtcmd_render_useresource *)c_pso.next.ptr)->usage == WMTResourceUsageRead && ur[nur - 1].usage == (enum WMTResourceUsage)(WMTResourceUsageRead | WMTResourceUsageWrite),
           "SRVs are declared for read, UAVs for read and write");
    expect(ur[1].stages == (WMTRenderStageVertex | WMTRenderStageFragment), "the stages are the draw's");
  }
  {   /* the chain is only the pipeline command: the tail follows the list */
    mad_device dev{}; dev.nsrv = 2; for (int i = 0; i < 2; i++) dev.srv_res[i] = &rs[i];
    mad_exec e{}; wmtcmd_render_setpso c_pso{}; wmtcmd_render_useresource ur[256]{}; unsigned nur = 0, i = 0; int held = 0;
    wmtcmd_base *tail = (wmtcmd_base *)&c_pso;
    run(&e, &dev, c_pso, tail, ur, nur, i, 3, true, held);
    expect(tail == (wmtcmd_base *)&ur[1] && c_pso.next.ptr == &ur[0] && ur[1].next.ptr == nullptr, "a chain of only the pipeline command: the tail moves to the last declaration");
  }
  {   /* the encoder already has some */
    mad_device dev{}; dev.nsrv = 3; for (int i = 0; i < 3; i++) dev.srv_res[i] = &rs[i];
    mad_exec e{}; e.seen.insert({1001, WMTResourceUsageRead});
    wmtcmd_render_setpso c_pso{}; wmtcmd_render_useresource ur[256]{}; unsigned nur = 0, i = 0; int held = 0; wmtcmd_base d{}; c_pso.next.ptr = &d; wmtcmd_base *tail = &d;
    run(&e, &dev, c_pso, tail, ur, nur, i, 3, true, held);
    expect(nur == 2 && ((wmtcmd_render_useresource *)c_pso.next.ptr)->resource == 1000 && ((wmtcmd_render_useresource *)((wmtcmd_base *)c_pso.next.ptr)->next.ptr)->resource == 1002,
           "a resource the encoder already holds is not declared again");
  }
  {   /* 256 at most; the lock is still taken */
    mad_device dev{}; dev.nsrv = 300; for (int i = 0; i < 300; i++) dev.srv_res[i] = &rs[i];
    mad_exec e{}; wmtcmd_render_setpso c_pso{}; wmtcmd_render_useresource ur[256]{}; unsigned nur = 10, i = 0; int held = 0; wmtcmd_base d{}; c_pso.next.ptr = &d; wmtcmd_base *tail = &d;
    run(&e, &dev, c_pso, tail, ur, nur, i, 3, true, held);
    expect(nur == 256 && held == 1, "never more than 256 entries in all");
  }
  {   /* nothing viewed */
    mad_device dev{}; mad_exec e{}; wmtcmd_render_setpso c_pso{}; wmtcmd_render_useresource ur[256]{}; unsigned nur = 0, i = 0; int held = 0; wmtcmd_base d{}; c_pso.next.ptr = &d; wmtcmd_base *tail = &d;
    run(&e, &dev, c_pso, tail, ur, nur, i, 3, true, held);
    expect(c_pso.next.ptr == &d && held == 1 && dev.lock_state == 1, "no views: the chain is untouched, the lock is still held for the encode");
  }
  return fails;
}
'''
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "h.cpp").write_text(harness)
        flags = ["-std=c++17", "-O1", "-g", "-Wall", "-Wno-unused-function", "-Wno-unused-variable", "-Wno-unused-parameter", "-Wno-parentheses"]
        b = subprocess.run([cxx, *flags, "-fsanitize=address,undefined", "-o", str(t / "h"), str(t / "h.cpp")], capture_output=True, text=True)
        if b.returncode:
            b = subprocess.run([cxx, *flags, "-o", str(t / "h"), str(t / "h.cpp")], capture_output=True, text=True)
        check("the new block of exec_draw compiles on the host with fakes", b.returncode == 0)
        if b.returncode:
            print(b.stderr[-3500:])
        else:
            r = subprocess.run([str(t / "h")], capture_output=True, text=True)
            print(r.stdout.rstrip())
            if r.returncode:
                print(r.stderr[-1500:])
            check("the block builds the chain as described", r.returncode == 0)

print("FAILED: hold view lists" if failures else "PASS: hold view lists")
sys.exit(1 if failures else 0)
