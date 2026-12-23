#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""DXMT Direct3D 9: a non-indexed draw refreshes only the vertex bytes it reads (keyed: on only with env DXMT_D9_VB_RANGE=1).

Resident Evil 4 (2005, B1TDSR, build 686) ran at 4 FPS: it locks one dynamic ~3.8 MB vertex buffer 210 times a frame (1 to 256 bytes
each, a DrawPrimitive after each) and the whole-mirror refresh copied the whole buffer for every draw, 788 MB a frame. The vertex-buffer
range refresh is the counterpart of the index-buffer one and reuses its state machine (d3d9_ib_range.hpp); d3d9_vb_range.hpp holds what
is specific to vertex buffers.
"""
import os, pathlib, shutil, subprocess, sys, tempfile

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name)
    if not cond:
        ok = False
        if detail:
            print('     ' + str(detail)[:2000])


# The device's side as a program: the harness around the cut-out RefreshVertexBuffersForDraw (FUNCTION_SLOT).
GLUE_HARNESS = r"""
#include "d3d9.h"
#include "d3d9_process_vertices.hpp"
#include "d3d9_vb_range.hpp"
#include <cstdint>
#include <cstdio>
#include <vector>
namespace dxmt {
inline constexpr unsigned D3D9_MAX_VERTEX_STREAMS = 16;
struct Call { int id; int kind; uint32_t lo, hi; };   // kind 0: range, 1: whole refresh, 2: noteWholeRead
static std::vector<Call> g_calls;
struct MTLD3D9VertexBuffer {
  int id; UINT sz;
  UINT size() const { return sz; }
  void refreshRange(uint32_t lo, uint32_t hi) { g_calls.push_back({id, 0, lo, hi}); }
  void refreshWholeMirror() { g_calls.push_back({id, 1, 0, 0}); }
  void noteWholeRead() { g_calls.push_back({id, 2, 0, 0}); }
};
struct MTLD3D9VertexDeclaration {
  std::vector<D3DVERTEXELEMENT9> e;
  const D3DVERTEXELEMENT9 *elements() const { return e.data(); }
  UINT elementCount() const { return (UINT)e.size(); }
};
template <class T> struct Slot { T *p = nullptr; T *ptr() const { return p; } T *operator->() const { return p; } };   // Com<T, false>
struct MTLD3D9Device {
  Slot<MTLD3D9VertexBuffer> m_vertexBuffers[D3D9_MAX_VERTEX_STREAMS];
  UINT m_streamOffsets[D3D9_MAX_VERTEX_STREAMS] = {}, m_streamStrides[D3D9_MAX_VERTEX_STREAMS] = {}, m_streamFreq[D3D9_MAX_VERTEX_STREAMS];
  Slot<MTLD3D9VertexDeclaration> m_vertexDeclaration;
  MTLD3D9Device() { for (UINT &f : m_streamFreq) f = 1; }
  void RefreshVertexBuffersForDraw(uint32_t vb_first, uint64_t vb_count);
};
FUNCTION_SLOT
}
using namespace dxmt;
static int fails;
#define EXPECT(c, ...) do { if (!(c)) { printf("FAIL "); printf(__VA_ARGS__); printf("\n"); fails++; } } while (0)
static D3DVERTEXELEMENT9 el(WORD stream, WORD offset, BYTE type) { D3DVERTEXELEMENT9 e = {stream, offset, type, 0, 0, 0}; return e; }
static D3DVERTEXELEMENT9 endEl() { D3DVERTEXELEMENT9 e = D3DDECL_END(); return e; }
static bool is(const std::vector<Call> &c, std::initializer_list<Call> want) {
  if (c.size() != want.size()) return false;
  size_t i = 0;
  for (const Call &w : want) { const Call &g = c[i++]; if (g.id != w.id || g.kind != w.kind || g.lo != w.lo || g.hi != w.hi) return false; }
  return true;
}
static void dump(const char *what) { printf("  %s:", what); for (const Call &c : g_calls) printf(" {%d,%d,%u,%u}", c.id, c.kind, c.lo, c.hi); printf("\n"); }

int main() {
  MTLD3D9VertexBuffer a{0, 4096}, b{1, 2048};
  MTLD3D9VertexDeclaration fvf;   // position, normal, texcoord: 32 bytes of vertex
  fvf.e = {el(0, 0, D3DDECLTYPE_FLOAT3), el(0, 12, D3DDECLTYPE_FLOAT3), el(0, 24, D3DDECLTYPE_FLOAT2), endEl()};
  auto fresh = [&](MTLD3D9Device &d) { g_calls.clear(); d.m_vertexDeclaration.p = &fvf; d.m_vertexBuffers[0].p = &a; d.m_streamOffsets[0] = 16; d.m_streamStrides[0] = 32; };

  { MTLD3D9Device d; fresh(d); d.RefreshVertexBuffersForDraw(10, 6);
    EXPECT(is(g_calls, {{0, 0, 16 + 320, 16 + 512}}), "one stream, extent 32 = stride: its range [offset + 10 * 32, + 6 * 32)"); if (fails) dump("got"); }
  { MTLD3D9Device d; fresh(d); d.m_streamStrides[0] = 28; d.RefreshVertexBuffersForDraw(10, 6);
    EXPECT(is(g_calls, {{0, 1, 0, 0}, {0, 2, 0, 0}}), "a declaration that reaches past the stride (32 > 28): the whole refresh, the whole buffer read"); }
  { MTLD3D9Device d; fresh(d); d.m_streamStrides[0] = 0; d.RefreshVertexBuffersForDraw(10, 6);
    EXPECT(is(g_calls, {{0, 1, 0, 0}, {0, 2, 0, 0}}), "stride 0: whole"); }
  { MTLD3D9Device d; fresh(d); d.m_streamFreq[3] = 0x80000001u; d.RefreshVertexBuffersForDraw(10, 6);
    EXPECT(is(g_calls, {{0, 1, 0, 0}, {0, 2, 0, 0}}), "instance data on a stream: whole on every stream"); }
  { MTLD3D9Device d; fresh(d); d.m_streamFreq[0] = 0x40000003u; d.RefreshVertexBuffersForDraw(10, 6);
    EXPECT(is(g_calls, {{0, 1, 0, 0}, {0, 2, 0, 0}}), "indexed data (instancing) on stream 0: whole"); }
  { MTLD3D9Device d; fresh(d); d.m_vertexDeclaration.p = nullptr; d.RefreshVertexBuffersForDraw(10, 6);
    EXPECT(is(g_calls, {{0, 1, 0, 0}, {0, 2, 0, 0}}), "no vertex declaration: whole"); }
  { MTLD3D9Device d; fresh(d); d.RefreshVertexBuffersForDraw(d9vb::kWhole, 0);
    EXPECT(is(g_calls, {{0, 1, 0, 0}, {0, 2, 0, 0}}), "no range given (indexed, user pointer): whole"); }
  { MTLD3D9Device d; fresh(d); d.RefreshVertexBuffersForDraw(1000, 6);
    EXPECT(is(g_calls, {{0, 1, 0, 0}, {0, 2, 0, 0}}), "a range outside the buffer: whole"); }
  { MTLD3D9Device d; fresh(d); d.RefreshVertexBuffersForDraw(10, 0);
    EXPECT(is(g_calls, {{0, 1, 0, 0}, {0, 2, 0, 0}}), "no vertices: whole"); }
  { MTLD3D9Device d; fresh(d); d.m_vertexBuffers[2].p = &a; d.m_streamStrides[2] = 32; d.RefreshVertexBuffersForDraw(10, 6);
    EXPECT(is(g_calls, {{0, 1, 0, 0}, {0, 2, 0, 0}, {0, 1, 0, 0}, {0, 2, 0, 0}}), "one buffer on two streams: whole on both"); }
  { // two buffers, a stream-1 declaration, the end marker and an element past the stream cap are ignored by the scan
    MTLD3D9VertexDeclaration two;
    two.e = {el(0, 0, D3DDECLTYPE_FLOAT3), el(0, 12, D3DDECLTYPE_FLOAT3), el(0, 24, D3DDECLTYPE_FLOAT2), el(1, 0, D3DDECLTYPE_FLOAT2),
             el(1, 8, D3DDECLTYPE_FLOAT2), el(20, 0, D3DDECLTYPE_FLOAT4), endEl()};
    MTLD3D9Device d; fresh(d); d.m_vertexDeclaration.p = &two; d.m_streamStrides[0] = 32; d.m_streamOffsets[0] = 0;
    d.m_vertexBuffers[1].p = &b; d.m_streamStrides[1] = 16; d.m_streamOffsets[1] = 8;
    d.RefreshVertexBuffersForDraw(5, 6);
    EXPECT(is(g_calls, {{0, 0, 160, 352}, {1, 0, 88, 184}}), "two streams: each its own range, in stream order; the end marker and stream 20 change nothing");
    if (fails) dump("got"); }
  { MTLD3D9Device d; fresh(d); d.m_vertexBuffers[1].p = nullptr; d.RefreshVertexBuffersForDraw(10, 6);
    EXPECT(is(g_calls, {{0, 0, 336, 528}}), "an unbound stream: nothing"); }
  { MTLD3D9VertexDeclaration none; none.e = {endEl()};
    MTLD3D9Device d; fresh(d); d.m_vertexDeclaration.p = &none; d.RefreshVertexBuffersForDraw(10, 6);
    EXPECT(is(g_calls, {{0, 0, 336, 528}}), "a declaration with no element: nothing reaches past the stride, the range stands"); }
  { // the largest 32-bit numbers: no wrap-around into a small range
    MTLD3D9Device d; fresh(d); d.m_streamOffsets[0] = 0xffffffffu; d.m_streamStrides[0] = 0xffffffffu; d.RefreshVertexBuffersForDraw(0xfffffff0u, 0xffffffffffull);
    EXPECT(is(g_calls, {{0, 1, 0, 0}, {0, 2, 0, 0}}), "the largest offset, stride and start: whole, no overflow"); }
  if (!fails) puts("glue-ok");
  return fails != 0;
}
"""

HEADERS = ['d3d9_ib_range.hpp', 'd3d9_vb_range.hpp']
src = R / 'dxmt/src/d3d9'
cxx = shutil.which('c++') or shutil.which('clang++')


def stage(root):
    """A copy of the range headers at root/dxmt/src/d3d9 (the host builds write beside them)."""
    d = root / 'dxmt/src/d3d9'
    d.mkdir(parents=True)
    for f in HEADERS:
        shutil.copy(src / f, d / f)
    return d


with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    d = stage(t)
    dv = (src / 'd3d9_device.cpp').read_text()

    # ---------------------------------------------------------------- the bookkeeping on the host
    if not cxx:
        print('skip the host compile: no C++ compiler')
    else:
        harness = r'''
#include "d3d9_vb_range.hpp"
#include <cstdio>
#include <cstring>
#include <memory>
#include <random>
#include <vector>
using namespace dxmt;
using namespace dxmt::d9vb;
using d9ib::Action;
using d9ib::RangeState;

static int fails;
#define EXPECT(c, ...) do { if (!(c)) { printf("FAIL "); printf(__VA_ARGS__); printf("\n"); fails++; } } while (0)
typedef unsigned long long ull;

// The number of vertices of a primitive, written out here once more and independently of d9vb::vertexCount (the model's truth).
static uint64_t trueVertices(uint32_t prim, uint32_t n) {
  switch (prim) {
  case 1: return n;
  case 2: return 2ull * n;
  case 3: return n + 1ull;
  case 4: return 3ull * n;
  case 5: case 6: return n + 2ull;
  }
  return 0;
}

// One vertex buffer as MTLD3D9VertexBuffer acts on its state (d3d9_buffer.cpp), against GPU generations that are kept for ever.
struct Vb {
  uint32_t size;
  bool dirty, writeLocked = false;
  int lockCount = 0;
  std::vector<uint8_t> mirror;
  std::vector<std::vector<uint8_t>> gens;
  uint32_t cur = 0;
  RangeState st;
  ull bytes = 0, renames = 0, wholes = 0, skips = 0, stores = 0, storesRenamed = 0;
  // initially_dirty: a pool other than DEFAULT (the first refresh stores the mirror into a generation of unknown contents, 0xEE here);
  // otherwise a DEFAULT buffer nobody has written: generation and mirror are both zero.
  Vb(uint32_t s, bool initially_dirty) : size(s), dirty(initially_dirty), mirror(s, 0) {
    gens.push_back(std::vector<uint8_t>(s, initially_dirty ? 0xEE : 0));
  }
  void rename() { gens.push_back(std::vector<uint8_t>(size, 0xEE)); cur = (uint32_t)gens.size() - 1; renames++; }
  void refreshWholeMirror() {
    if (!dirty) return;
    rename();
    gens[cur] = mirror; bytes += size; wholes++;
    dirty = writeLocked;
    st.onWholeStored(writeLocked, size);
  }
  void noteWholeRead() { st.onWholeRead(size); }
  void refreshRange(uint32_t lo, uint32_t hi) {
    Action a = onRangeDraw(st, dirty, writeLocked, lo, hi);
    if (a == Action::Skip) { skips++; return; }
    if (a == Action::Whole) { dirty = true; refreshWholeMirror(); return; }
    bool renamed = a == Action::RenameStore;
    if (renamed) rename();
    memcpy(gens[cur].data() + lo, mirror.data() + lo, hi - lo); bytes += hi - lo;
    (renamed ? storesRenamed : stores)++;
    st.onRangeStored(lo, hi, renamed, writeLocked);
    dirty = true;
  }
  void lock(bool write) { if (write) { dirty = true; writeLocked = true; st.onWriteLock(); } lockCount++; }
  void unlock() { if (lockCount > 0) lockCount--; if (lockCount == 0) writeLocked = false; }
  void write(std::mt19937 &rng, uint32_t lo, uint32_t hi) { for (uint32_t i = lo; i < hi; i++) mirror[i] = (uint8_t)(rng() | 1); }
  ull rangeStores() const { return stores + storesRenamed; }
};

// What the GPU will read from a generation, and what it must find there.
struct Rec { Vb *vb; uint32_t gen, lo, hi; std::vector<uint8_t> expect; };

// The device's side (MTLD3D9Device::BuildDrawCapture + RefreshVertexBuffersForDraw) over up to 16 streams.
struct Dev {
  bool declared = true;
  Vb *vb[kMaxStreams] = {};
  uint32_t offset[kMaxStreams] = {}, stride[kMaxStreams] = {}, extent[kMaxStreams] = {}, freq[kMaxStreams];
  std::vector<Rec> recs;
  Dev() { for (uint32_t &f : freq) f = 1; }
  void bind(uint32_t s, Vb *b, uint32_t off, uint32_t str, uint32_t ext) { vb[s] = b; offset[s] = off; stride[s] = str; extent[s] = ext; }

  void refresh(uint32_t first, uint64_t count) {
    StreamIn in[kMaxStreams];
    for (uint32_t s = 0; s < kMaxStreams; s++) in[s] = {vb[s], offset[s], stride[s], extent[s], vb[s] ? vb[s]->size : 0};
    StreamPlan plan[kMaxStreams];
    planDraw(first, count, declared, freq, in, plan);
    for (uint32_t s = 0; s < kMaxStreams; s++) {
      if (!vb[s]) continue;
      if (plan[s].range) vb[s]->refreshRange(plan[s].lo, plan[s].hi);
      else { vb[s]->refreshWholeMirror(); vb[s]->noteWholeRead(); }
    }
  }
  // Whether the model expects a stream of this draw to hold only its range (everything the range rests on is true), written independently.
  bool expectRange(uint32_t s, uint32_t first, uint64_t count) const {
    if (first == kWhole || count == 0 || !declared) return false;
    for (uint32_t t = 0; t < kMaxStreams; t++) if (freq[t] != 1) return false;
    if (stride[s] == 0 || extent[s] > stride[s]) return false;
    for (uint32_t t = 0; t < kMaxStreams; t++) if (t != s && vb[t] == vb[s]) return false;
    return offset[s] + (ull)first * stride[s] < vb[s]->size;
  }
  // `passed`: the count the device hands BuildDrawCapture; `real`: the vertices the draw really reads. first == kWhole: no range given.
  void draw(uint32_t first, uint64_t passed, uint64_t real) {
    refresh(first, passed);
    for (uint32_t s = 0; s < kMaxStreams; s++) {
      if (!vb[s]) continue;
      Vb &v = *vb[s];
      uint32_t lo = 0, hi = v.size;
      if (expectRange(s, first, real)) {
        const ull a = offset[s] + (ull)first * stride[s];
        ull e = offset[s] + (ull)(first + real - 1) * stride[s] + extent[s];   // the last vertex's last declared byte
        if (e > v.size) e = v.size;
        if (extent[s] == 0 || e <= a) continue;
        lo = (uint32_t)a; hi = (uint32_t)e;
      }
      recs.push_back({&v, v.cur, lo, hi, std::vector<uint8_t>(v.mirror.begin() + lo, v.mirror.begin() + hi)});
    }
  }
  void wholeDraw() { draw(kWhole, 0, 0); }
  // DrawPrimitive: the device passes vertexCount(), the draw reads trueVertices().
  void dp(uint32_t prim, uint32_t n, uint32_t first) { draw(first, vertexCount(prim, n), trueVertices(prim, n)); }
  // The GPU runs every recorded draw after the CPU is done: the worst case for an overwrite.
  bool verify(const char *what) {
    for (size_t i = 0; i < recs.size(); i++) {
      const Rec &r = recs[i];
      if (memcmp(r.vb->gens[r.gen].data() + r.lo, r.expect.data(), r.hi - r.lo)) {
        printf("FAIL %s: draw %zu of [%u, %u) in generation %u reads bytes it was not recorded with\n", what, i, r.lo, r.hi, r.gen);
        fails++;
        return false;
      }
    }
    return true;
  }
};

static void fill(Vb &v, std::mt19937 &rng) { v.lock(true); v.write(rng, 0, v.size); v.unlock(); }

static void units() {
  EXPECT(vertexCount(1, 5) == 5 && vertexCount(2, 5) == 10 && vertexCount(3, 5) == 6 && vertexCount(4, 5) == 15 &&
         vertexCount(5, 5) == 7 && vertexCount(6, 5) == 7, "vertex counts: points N, lines 2N, line strip N+1, triangles 3N, strip and fan N+2");
  EXPECT(vertexCount(0, 5) == 0 && vertexCount(7, 5) == 0 && vertexCount(99, 1) == 0, "vertex count of an unknown type is 0");
  EXPECT(vertexCount(4, 0xffffffffu) == 3ull * 0xffffffffull && vertexCount(2, 0xffffffffu) == 2ull * 0xffffffffull, "vertex count does not wrap at 32 bits");
  for (uint32_t p = 1; p <= 6; p++) for (uint32_t n = 1; n < 40; n++) EXPECT(vertexCount(p, n) == trueVertices(p, n), "vertex count %u %u", p, n);
  uint32_t lo = 7, hi = 7;
  EXPECT(streamRange(2, 3, 100, 32, 4096, lo, hi) && lo == 164 && hi == 260, "range: offset + first*stride to offset + (first+count)*stride");
  lo = hi = 7;
  EXPECT(!streamRange(0, 3, 0, 0, 4096, lo, hi) && lo == 7 && hi == 7, "stride 0: no range, outputs untouched");
  EXPECT(!streamRange(0, 0, 0, 32, 4096, lo, hi), "no vertices: no range");
  EXPECT(!streamRange(1000, 3, 0, 32, 4096, lo, hi) && !streamRange(0, 3, 4096, 32, 4096, lo, hi), "starting at or past the end: no range");
  EXPECT(streamRange(120, 100, 0, 32, 4096, lo, hi) && lo == 3840 && hi == 4096, "clipped to the buffer");
  EXPECT(streamRange(0, 1ull << 40, 0, 32, 1000, lo, hi) && lo == 0 && hi == 1000, "a huge count is cut to the buffer without overflow");
  EXPECT(!streamRange(0xfffffff0u, 0xffffffffffull, 0xffffffffu, 0xffffffffu, 0xffffffffu, lo, hi), "the largest 32-bit factors: no range, no overflow");
  EXPECT(streamRange(0, 0xffffffffffull, 0, 1, 0xffffffffu, lo, hi) && lo == 0 && hi == 0xffffffffu, "the largest buffer");
  uint32_t one[kMaxStreams], two[kMaxStreams];
  for (uint32_t s = 0; s < kMaxStreams; s++) { one[s] = 1; two[s] = 1; }
  EXPECT(defaultFrequencies(one, kMaxStreams), "frequencies 1: default");
  two[9] = 0x40000001u;
  EXPECT(!defaultFrequencies(two, kMaxStreams), "an indexed-data frequency on any stream is not the default");
  two[9] = 0x80000001u;
  EXPECT(!defaultFrequencies(two, kMaxStreams), "an instance-data frequency on any stream is not the default");
  two[9] = 2;
  EXPECT(!defaultFrequencies(two, kMaxStreams), "a plain divider is not the default");
  two[9] = 0;
  EXPECT(!defaultFrequencies(two, kMaxStreams), "a zero frequency is not the default");

  // planDraw, case by case.
  int a, b;
  StreamIn in[kMaxStreams];
  StreamPlan plan[kMaxStreams];
  auto fresh = [&] { for (StreamIn &i : in) i = {nullptr, 0, 0, 0, 0}; in[0] = {&a, 16, 32, 28, 4096}; in[1] = {&b, 0, 16, 16, 2048}; };
  fresh();
  planDraw(10, 6, true, one, in, plan);
  EXPECT(plan[0].range && plan[0].lo == 16 + 320 && plan[0].hi == 16 + 512 && plan[1].range && plan[1].lo == 160 && plan[1].hi == 256 && !plan[2].range,
         "plan: every bound stream gets its own range, an unbound one nothing");
  planDraw(kWhole, 0, true, one, in, plan);
  EXPECT(!plan[0].range && !plan[1].range, "plan: no range given (indexed, user pointer): whole");
  planDraw(10, 0, true, one, in, plan);
  EXPECT(!plan[0].range, "plan: no vertices: whole");
  planDraw(10, 6, false, one, in, plan);
  EXPECT(!plan[0].range && !plan[1].range, "plan: no vertex declaration: whole");
  planDraw(10, 6, true, two, in, plan);
  EXPECT(!plan[0].range && !plan[1].range, "plan: a frequency other than 1 on any stream: whole on all");
  fresh(); in[0].stride = 0;
  planDraw(10, 6, true, one, in, plan);
  EXPECT(!plan[0].range && plan[1].range, "plan: a stride of 0 makes that stream whole, the other keeps its range");
  fresh(); in[0].extent = 33;
  planDraw(10, 6, true, one, in, plan);
  EXPECT(!plan[0].range && plan[1].range, "plan: an element reaching past the stride: that stream whole");
  fresh(); in[0].extent = 32;
  planDraw(10, 6, true, one, in, plan);
  EXPECT(plan[0].range, "plan: an element ending exactly at the stride is fine");
  fresh(); in[2] = {&a, 0, 32, 32, 4096};
  planDraw(10, 6, true, one, in, plan);
  EXPECT(!plan[0].range && !plan[2].range && plan[1].range, "plan: one buffer on two streams: both whole, the others keep their ranges");
  fresh();
  planDraw(0xffffffffu, 6, true, one, in, plan);
  EXPECT(!plan[0].range, "plan: StartVertex 0xffffffff is the no-range value: whole");
  planDraw(5000, 6, true, one, in, plan);
  EXPECT(!plan[0].range && !plan[1].range, "plan: a range outside the buffer: whole");

  // onRangeDraw: a buffer that is not dirty stores nothing and records the read.
  RangeState rs;
  EXPECT(onRangeDraw(rs, false, false, 100, 200) == Action::Skip && rs.reads.n == 1 && rs.reads.lo[0] == 100 && rs.reads.hi[0] == 200,
         "a current buffer: skip, the read recorded");
  EXPECT(onRangeDraw(rs, true, false, 100, 150) == Action::RenameStore, "a dirty buffer: the state machine (bytes read before: rename)");
  EXPECT(onRangeDraw(rs, true, false, 300, 350) == Action::Store, "a dirty buffer: the state machine (fresh bytes: store)");
}

// Resident Evil 4: one dynamic vertex buffer, 210 locks a frame of 1 to 256 bytes, a DrawPrimitive after each, the offset rising.
static void re4(uint32_t size, int frames, const char *name, bool print) {
  std::mt19937 rng(686);
  Vb v(size, false);                                 // DEFAULT + DYNAMIC: dirty from the first lock on
  Dev d;
  d.bind(0, &v, 0, 32, 32);
  const uint32_t prims[] = {1, 2, 3, 4, 5, 6};
  const uint32_t maxn[] = {8, 4, 5, 2, 6, 6};
  uint32_t off = 0, draws = 0, wraps = 0;
  ull drawn = 0;
  for (int f = 0; f < frames; f++) {
    for (int i = 0; i < 210; i++) {
      uint32_t k = rng() % 6, n = 1 + rng() % maxn[k];
      uint64_t nv = trueVertices(prims[k], n);
      uint32_t bytes = (uint32_t)(nv * 32);
      if (off + bytes > size) { off = 0; wraps++; }
      v.lock(true);                                  // NOOVERWRITE (DISCARD at the wrap): any write lock is the same
      v.write(rng, off, off + bytes);
      v.unlock();
      d.dp(prims[k], n, off / 32);
      drawn += bytes; draws++;
      off += bytes;
    }
  }
  d.verify(name);
  if (print)
    printf("%s: %u draws, %u wraps: %llu bytes stored (the whole-mirror refresh: %llu), %llu renames, %llu whole copies, %llu already stored\n",
           name, draws, wraps, v.bytes, (ull)draws * size, v.renames, v.wholes, v.skips);
  EXPECT(v.wholes == 0, "%s: no whole copy", name);
  EXPECT(v.bytes == drawn, "%s: only the vertices the draws read are stored (%llu of %llu)", name, v.bytes, drawn);
  EXPECT(v.rangeStores() == draws && v.skips == 0, "%s: one range store per draw", name);
  EXPECT(v.renames == wraps, "%s: a rename only where a rewrite meets bytes a draw read, the wrap (%llu renames, %u wraps)", name, v.renames, wraps);
}

static void rewrite() {
  std::mt19937 rng(3);
  Vb v(4096, false);
  Dev d;
  d.bind(0, &v, 0, 32, 32);
  fill(v, rng);
  d.dp(4, 3, 0);                                     // A reads [0, 288)
  EXPECT(v.stores == 1 && v.bytes == 288 && v.renames == 0 && v.wholes == 0, "A stores its 288 bytes, nothing else");
  v.lock(true); v.write(rng, 0, 288); v.unlock();    // the application rewrites what A read
  d.dp(4, 3, 0);                                     // B reads the same bytes
  EXPECT(v.renames == 1 && v.storesRenamed == 1 && v.bytes == 576 && v.wholes == 0,
         "a rewrite of bytes an earlier draw read renames, and the fresh generation takes the range only (renames %llu, bytes %llu)", v.renames, v.bytes);
  EXPECT(v.cur == 1 && memcmp(v.gens[0].data(), v.gens[1].data(), 288) != 0, "the earlier draw keeps the old bytes in its generation");
  v.lock(true); v.write(rng, 1000, 1096); v.unlock();
  d.dp(4, 1, 1000 / 32 + 1);                         // elsewhere in the fresh generation: no rename
  EXPECT(v.renames == 1, "bytes nobody read are stored in place");
  d.verify("rewrite");
}

static void secondDraw() {
  std::mt19937 rng(4);
  Vb v(4096, false);
  Dev d;
  d.bind(0, &v, 0, 32, 32);
  fill(v, rng);
  d.dp(4, 3, 0);                                     // [0, 288)
  d.dp(4, 3, 0);                                     // the same again: nothing to store
  d.dp(1, 4, 2);                                     // inside it: nothing to store
  EXPECT(v.stores == 1 && v.skips == 2 && v.bytes == 288, "a second draw over stored bytes stores nothing (stores %llu skips %llu)", v.stores, v.skips);
  d.dp(4, 3, 9);                                     // [288, 576), next to it
  d.dp(1, 18, 0);                                    // [0, 576): the two merged
  EXPECT(v.stores == 2 && v.skips == 3 && v.bytes == 576 && v.renames == 0, "an adjacent range stores only itself; the union is covered");
  d.verify("second draw");
}

static void discardAndLocks() {
  std::mt19937 rng(5);
  Vb v(8192, false);
  Dev d;
  d.bind(0, &v, 0, 32, 32);
  v.lock(true); v.write(rng, 0, 1024); v.unlock();   // NOOVERWRITE
  d.dp(1, 32, 0);                                    // [0, 1024)
  d.dp(1, 32, 0);                                    // covered
  EXPECT(v.skips == 1 && v.renames == 0, "before the lock: covered");
  v.lock(true); v.write(rng, 0, 512); v.unlock();    // DISCARD: the application starts over (the flags change nothing here)
  d.dp(1, 16, 0);                                    // [0, 512): an earlier draw read these bytes
  EXPECT(v.renames == 1 && v.skips == 1, "after a DISCARD lock the bytes an earlier draw read are not stored in place");
  d.dp(1, 16, 16);                                   // [512, 1024): written by nobody since, but the lock means any stored byte may change
  EXPECT(v.skips == 1 && v.stores + v.storesRenamed == 3, "after a write lock stored bytes are stored again (a draw is not covered by what was stored before the lock)");
  v.lock(false);                                     // a read-only lock changes nothing
  v.unlock();
  d.dp(1, 16, 16);
  EXPECT(v.skips == 2, "a read-only lock does not forget the stored bytes");
  // a lock held across the draws: every draw stores its range, none is skipped
  v.lock(true); v.write(rng, 2048, 2048 + 128);
  d.dp(1, 4, 64); d.dp(1, 4, 64);
  EXPECT(v.skips == 2, "while the buffer is still locked a draw is never skipped");
  v.write(rng, 2048, 2048 + 128);
  d.dp(1, 4, 64);
  v.unlock();
  d.verify("discard");
}

static void whole() {
  struct Case { const char *what; void (*setup)(Dev &, Vb &, Vb &); };
  static const Case cases[] = {
    {"instancing (instance data on stream 1)", [](Dev &d, Vb &, Vb &) { d.freq[1] = 0x80000001u; }},
    {"instancing (indexed data on stream 0)", [](Dev &d, Vb &, Vb &) { d.freq[0] = 0x40000004u; }},
    {"a plain frequency divider", [](Dev &d, Vb &, Vb &) { d.freq[3] = 2; }},
    {"stride 0", [](Dev &d, Vb &a, Vb &) { d.bind(0, &a, 0, 0, 32); }},
    {"a declaration element past the stride", [](Dev &d, Vb &a, Vb &) { d.bind(0, &a, 0, 32, 36); }},
    {"no vertex declaration", [](Dev &d, Vb &, Vb &) { d.declared = false; }},
    {"one buffer on two streams", [](Dev &d, Vb &a, Vb &) { d.bind(1, &a, 16, 32, 32); }},
    {"a range outside the buffer", [](Dev &d, Vb &a, Vb &) { d.bind(0, &a, 100000, 32, 32); }},
  };
  for (const Case &c : cases) {
    std::mt19937 rng(7);
    Vb a(4096, false), b(2048, false);
    Dev d;
    d.bind(0, &a, 0, 32, 32);
    fill(a, rng);
    c.setup(d, a, b);
    d.dp(4, 3, 0);
    EXPECT(a.wholes == 1 && a.bytes == 4096 && a.rangeStores() == 0 && a.skips == 0, "%s: the whole mirror, once (wholes %llu, range stores %llu)", c.what, a.wholes, a.rangeStores());
    d.dp(4, 3, 3);
    EXPECT(a.wholes == 1 && a.bytes == 4096, "%s: nothing more to copy until the next lock", c.what);
    d.verify(c.what);
  }
  {
    // draws that give no range: indexed, user pointer (and ProcessVertices' draws)
    std::mt19937 rng(8);
    Vb a(4096, false);
    Dev d;
    d.bind(0, &a, 0, 32, 32);
    fill(a, rng);
    d.wholeDraw();
    EXPECT(a.wholes == 1 && a.rangeStores() == 0, "no range given (indexed, user pointer): the whole mirror");
    EXPECT(a.st.reads.n == 1 && a.st.reads.lo[0] == 0 && a.st.reads.hi[0] == 4096, "...and the whole buffer counts as read");
    a.lock(true); a.write(rng, 0, 64); a.unlock();
    d.dp(1, 2, 0);                                   // a range draw after it: the bytes were read, so it renames
    EXPECT(a.storesRenamed == 1 && a.renames == 2 && a.bytes == 4096 + 64, "a range draw after a whole draw of the generation renames and stores its range");
    d.verify("whole draw");
  }
  {
    // an unknown primitive type, and StartVertex 0xffffffff
    std::mt19937 rng(9);
    Vb a(4096, false);
    Dev d;
    d.bind(0, &a, 0, 32, 32);
    fill(a, rng);
    d.draw(0, vertexCount(99, 4), 0);
    EXPECT(a.wholes == 1 && a.rangeStores() == 0, "an unknown primitive type: the whole mirror");
    Vb b(4096, false);
    Dev e;
    e.bind(0, &b, 0, 32, 32);
    fill(b, rng);
    e.draw(0xffffffffu, 6, 6);
    EXPECT(b.wholes == 1 && b.rangeStores() == 0, "StartVertex 0xffffffff: the whole mirror");
    d.verify("unknown type"); e.verify("start vertex");
  }
}

static void sharedBuffer() {
  // One buffer on two streams with different, overlapping ranges: stored as one whole refresh, not as two ranges (the second range's
  // rename would drop the first).
  std::mt19937 rng(11);
  Vb a(4096, false);
  Dev d;
  d.bind(0, &a, 0, 32, 32);
  d.bind(1, &a, 16, 32, 32);
  fill(a, rng);
  d.dp(4, 3, 0);
  EXPECT(a.wholes >= 1 && a.rangeStores() == 0, "a buffer on two streams takes the whole refresh (wholes %llu, range stores %llu)", a.wholes, a.rangeStores());
  d.verify("shared");
}

static void streams() {
  // two buffers, two strides: each gets its own range
  std::mt19937 rng(12);
  Vb a(4096, false), b(2048, false);
  Dev d;
  d.bind(0, &a, 0, 32, 28);
  d.bind(1, &b, 8, 16, 12);
  fill(a, rng); fill(b, rng);
  d.dp(4, 2, 5);                                     // 6 vertices from 5
  EXPECT(a.stores == 1 && a.bytes == 6 * 32 && b.stores == 1 && b.bytes == 6 * 16 && a.wholes == 0 && b.wholes == 0,
         "two streams: each stores its own range (%llu, %llu)", a.bytes, b.bytes);
  d.wholeDraw();
  EXPECT(a.wholes == 1 && b.wholes == 1, "a draw without a range refreshes both whole");
  d.verify("streams");
}

static void fullSet() {
  // 40 draws over gaps, no lock between: the interval set (32) fills, one whole copy takes over, the rest are covered.
  std::mt19937 rng(13);
  const uint32_t size = 65536;
  Vb v(size, false);
  Dev d;
  d.bind(0, &v, 0, 32, 32);
  fill(v, rng);
  for (uint32_t i = 0; i < 40; i++) d.dp(1, 1, i * 2);
  EXPECT(v.wholes == 1 && v.stores == 32 && v.skips == 7 && v.bytes == 32 * 32 + size,
         "interval set full: 32 ranges, then one whole copy, then covered (wholes %llu, stores %llu, skips %llu)", v.wholes, v.stores, v.skips);
  d.verify("full set");
}

static void defaultPool() {
  // A DEFAULT buffer nobody has written: a draw of it stores nothing (as the whole refresh does) but its read is recorded, so the first
  // write of those bytes after it renames.
  std::mt19937 rng(14);
  Vb v(4096, false);
  Dev d;
  d.bind(0, &v, 0, 32, 32);
  d.dp(1, 2, 0);
  EXPECT(v.bytes == 0 && v.skips == 1 && v.renames == 0, "a buffer not dirty: nothing stored");
  v.lock(true); v.write(rng, 0, 64); v.unlock();
  d.dp(1, 2, 0);
  EXPECT(v.renames == 1 && v.storesRenamed == 1, "the first draw's read was recorded: the rewrite renames (renames %llu)", v.renames);
  d.verify("default pool");
  // a pool other than DEFAULT is dirty from the start: the first draw stores its range
  Vb m(4096, true);
  Dev e;
  e.bind(0, &m, 0, 32, 32);
  e.dp(1, 2, 3);
  EXPECT(m.stores == 1 && m.bytes == 64 && m.wholes == 0, "a managed buffer: the first draw stores its range");
  e.verify("managed");
}

static void randomRuns() {
  std::mt19937 rng(686);
  ull draws = 0, ranges = 0, wholes = 0, renames = 0;
  for (int run = 0; run < 400; run++) {
    const uint32_t nvb = 1 + rng() % 3;
    std::vector<std::unique_ptr<Vb>> own;
    for (uint32_t i = 0; i < nvb; i++) own.emplace_back(new Vb(1024 + rng() % 8192, rng() % 2));
    Dev d;
    const uint32_t ns = 1 + rng() % 3;
    for (uint32_t s = 0; s < ns; s++) {
      uint32_t stride = rng() % 12 == 0 ? 0 : 8 + (rng() % 8) * 8;
      uint32_t extent = rng() % 10 == 0 ? stride + 4 : (stride ? 1 + rng() % stride : 0);
      d.bind(s * 3, own[rng() % nvb].get(), rng() % 4 == 0 ? rng() % 64 : 0, stride, extent);
    }
    d.declared = rng() % 20 != 0;
    for (int op = 0; op < 400; op++) {
      Vb &v = *own[rng() % nvb];
      uint32_t k = rng() % 100;
      if (k < 10) v.lock(rng() % 4 != 0);
      else if (k < 20) v.unlock();
      else if (k < 40) { if (v.writeLocked) { uint32_t a = rng() % v.size, b = a + 1 + rng() % (v.size - a); v.write(rng, a, b); } }
      else if (k < 46) {                              // instancing now and then, and back to the default
        if (rng() % 3) { for (uint32_t &f : d.freq) f = 1; }
        else d.freq[rng() % kMaxStreams] = rng() % 2 ? 0x80000001u : 0x40000002u;
      }
      else if (k < 53) { d.wholeDraw(); draws++; }
      else {
        const uint32_t prim = 1 + rng() % 6, n = 1 + rng() % 12;
        d.dp(prim, n, rng() % 8 == 0 ? rng() % 200 : rng() % 24);
        draws++;
      }
    }
    for (auto &p : own) { ranges += p->rangeStores(); wholes += p->wholes; renames += p->renames; }
    if (!d.verify("random")) { printf("     run %d\n", run); return; }
  }
  printf("random-ok %llu draws, %llu range stores, %llu whole copies, %llu renames\n", draws, ranges, wholes, renames);
}

int main() {
  units();
  re4(3932160, 6, "re4", true);
  re4(65536, 12, "re4-wrap", true);
  rewrite();
  secondDraw();
  discardAndLocks();
  whole();
  sharedBuffer();
  streams();
  fullSet();
  defaultPool();
  randomRuns();
  if (!fails) puts("vb-range-ok");
  return fails != 0;
}
'''
        (d / 'h.cpp').write_text(harness)
        san = ['-fsanitize=address,undefined', '-fno-sanitize-recover=undefined', '-fno-omit-frame-pointer']
        bld = subprocess.run([cxx, '-std=c++17', '-O1', '-g', '-Wall', '-Wextra', '-Werror', '-Wno-missing-field-initializers'] + san +
                             ['-I', str(d), '-o', str(d / 'h'), str(d / 'h.cpp')], capture_output=True, text=True)
        check('d3d9_vb_range.hpp compiles on the host (C++17, -Wall -Wextra -Werror, ASan + UBSan)', bld.returncode == 0, bld.stderr)
        if bld.returncode == 0:
            env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0')
            res = subprocess.run([str(d / 'h')], capture_output=True, text=True, timeout=900, env=env)
            for l in res.stdout.splitlines():
                if l.startswith(('re4', 'random-ok')):
                    print('     ' + l)
            check('the model: bookkeeping units, the Resident Evil 4 pattern (no rename, no whole copy, only the vertices read), a rewrite, a '
                  'second draw, DISCARD and other locks, every whole-refresh case, the interval set full, 400 '
                  'random runs over up to three streams',
                  res.returncode == 0 and 'vb-range-ok' in res.stdout and 'random-ok' in res.stdout,
                  res.stdout[-1500:] + res.stderr[-1500:])

    # ---------------------------------------------------------------- the device's side, run: RefreshVertexBuffersForDraw is cut out of
    # d3d9_device.cpp and compiled against fakes of the vertex buffer, the declaration and the device's stream arrays (the real Direct3D headers
    # and the real decl_element_byte_size: needs the dxmt tree's include/native, as tests/host/check-dxmt-d9-direct-map.py does)
    if cxx:
        dxroot = src.parents[1]
        inc_dx, inc_win = dxroot / 'include/native/directx', dxroot / 'include/native/windows'
        pv, mx = src / 'd3d9_process_vertices.hpp', src / 'd3d9_matrix.hpp'
        start = dv.find('MTLD3D9Device::RefreshVertexBuffersForDraw(uint32_t vb_first, uint64_t vb_count) {')
        if start < 0:
            check('RefreshVertexBuffersForDraw is found in d3d9_device.cpp', False)
        elif not ((inc_dx / 'd3d9.h').is_file() and pv.is_file() and mx.is_file()):
            print('skip the device glue run: no Direct3D headers in the dxmt tree (include/native/directx)')
        else:
            start = dv.rfind('void\n', 0, start)
            fn = dv[start:dv.index('\n}\n', start) + 3]
            glue_harness = GLUE_HARNESS
            san2 = ['-fsanitize=address,undefined', '-fno-sanitize-recover=undefined']
            flags = ['-std=c++20', '-O1', '-g', '-Wall', '-Wno-unused-function', '-Wno-unused-variable', '-Wno-unknown-pragmas', '-Wno-extern-c-compat',
                     '-Wno-microsoft-exception-spec', '-Wno-ignored-attributes', '-Wno-unused-parameter']
            inc = ['-I', str(d), '-I', str(inc_dx), '-I', str(inc_win), '-I', str(dxroot / 'include')]

            def build_glue(function_text, name):
                g = d / name
                g.mkdir(exist_ok=True)
                for hn in ('d3d9_vb_range.hpp', 'd3d9_ib_range.hpp'):
                    shutil.copy(d / hn, g / hn)
                shutil.copy(pv, g / pv.name)
                shutil.copy(mx, g / mx.name)
                (g / 'g.cpp').write_text(glue_harness.replace('FUNCTION_SLOT', function_text))
                bb = subprocess.run([cxx] + flags + san2 + ['-I', str(g)] + inc[2:] + ['-o', str(g / 'g'), str(g / 'g.cpp')], capture_output=True, text=True)
                return g, bb

            g, gb = build_glue(fn, 'glue')
            check('RefreshVertexBuffersForDraw, cut out of d3d9_device.cpp, compiles on the host against the real Direct3D headers (ASan + UBSan)',
                  gb.returncode == 0, gb.stderr[-2500:])
            if gb.returncode == 0:
                gr = subprocess.run([str(g / 'g')], capture_output=True, text=True, timeout=300, env=dict(os.environ, ASAN_OPTIONS='detect_leaks=0'))
                check('the device side behaves: ranges per stream from the declaration extents, strides and offsets; whole for a declaration past the stride, '
                      'a stride of 0, instancing, no declaration, no range, a range outside the buffer, one buffer on two streams',
                      gr.returncode == 0 and 'glue-ok' in gr.stdout, gr.stdout[-1500:] + gr.stderr[-1500:])


print('PASS: DXMT D3D9 vertex-buffer range refresh' if ok else 'FAILED: DXMT D3D9 vertex-buffer range refresh')
sys.exit(0 if ok else 1)
