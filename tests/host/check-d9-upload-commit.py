#!/usr/bin/env python3
"""ml1490 D3D9 upload-ring bound (DXMT); no Wine, Metal or guest runs.

Device log 185: while a 32-bit D3D9 title loaded, DXMT's census showed the staging ring at
955 MB live in 83 blocks with 3 frees, and the process pinned at its memory ceiling. Texture
uploads stage into m_uploadRing, and a block is recycled only after the command buffer that
reads it retires; a loading screen uploads for a long time without Present, so nothing
retired. This runs the production RingBumpState (extracted from
dxmt_ring_bump_allocator.hpp, with a counting allocator) through that loading pattern, with
and without the ml1490 settle policy.
"""
from pathlib import Path
import subprocess, tempfile

root = Path(__file__).resolve().parents[2]
dx = root / "dxmt/src"
ring = (dx / "dxmt/dxmt_ring_bump_allocator.hpp").read_text()

# The real ring template with a counting allocator.
body = ring[ring.index("#if defined(__i386__) && !defined(DXMT_MADEIRA)\nconstexpr size_t kStagingBlockSize"):]
body = body[:body.index("class GpuPrivateBufferBlockAllocator")] + \
    body[body.index("template <typename Allocator, size_t BlockSize, class mutex>\nstd::pair"):]
body = body.replace("} // namespace dxmt", "")
harness = r"""
#include <cstdint>
#include <cstdio>
#include <cstddef>
#include <mutex>
#include <queue>
#include <string>
#include <utility>
#include <algorithm>
#define WARN(...) do {} while (0)
namespace dxmt {
// getExeName: dxmt's DXMT_SMALL_RINGS change (staging ring blocks for the programs it names) asks for it.
namespace env { inline std::string getEnvVar(const char *) { return ""; } inline std::string getExeName() { return ""; } }
// Every Madeira switch reads as unset: DXMT_RING_OVERSIZE_REUSE off, the
// upstream block lifetime, so only the settle policy differs between runs.
inline bool madeiraSwitch(const char *) { return false; }
struct Logger { template <typename... A> static void info(A &&...) {} };
using mutex = std::mutex;
inline uint64_t align(uint64_t v, uint64_t a) { return (v + a - 1) & ~(a - 1); }
""" + body + r"""
struct CountingAllocator {
  static inline uint64_t live = 0, peak = 0, made = 0;
  struct Block {
    uint64_t size = 0;
    Block() = default;
    Block(const Block &) = delete;
    Block(Block &&m) : size(m.size) { m.size = 0; }
    ~Block() { live -= size; }
  };
  Block allocate(size_t n) { Block b; b.size = n; live += n; made++; peak = std::max(peak, live); return b; }
};
}
using namespace dxmt;
// One loading screen: 900 uploads of 1.2 MB (about 1 GB) with no Present in between.
static uint64_t run(bool settle) {
  CountingAllocator::live = CountingAllocator::peak = CountingAllocator::made = 0;
  {
    RingBumpState<CountingAllocator> ring{CountingAllocator{}};
    uint64_t seq = 1, coherent = 0, staged = 0, commit_signal = 0;
    const uint64_t threshold = 64ull << 20;
    for (int i = 0; i < 900; i++) {
      const size_t bytes = 1200 * 1024;
      ring.allocate(seq, coherent, bytes, 16);
      staged += bytes;
      if (settle && staged >= threshold) {
        // settleUploadPressure: wait for the previous commit's copies, then commit this one.
        if (commit_signal) coherent = std::max(coherent, commit_signal);
        ring.seal_latest();          // commitCurrentChunkTimed seals m_uploadRing
        seq += 1;                    // FlushDrawBatch
        commit_signal = seq;         // emitCmdbufTailSignal signals this value ...
        seq += 1;                    // ... then bumps the sequence
        ring.free_blocks(coherent);
        staged = 0;
      }
    }
  }
  return CountingAllocator::peak;
}
int main() {
  const uint64_t before = run(false), after = run(true);
  std::printf("ring peak: without settle %llu MB, with settle %llu MB\n",
              (unsigned long long)(before >> 20), (unsigned long long)(after >> 20));
  if (before < (900ull << 20)) { std::printf("FAIL: the unsettled ring should hold the whole load\n"); return 1; }
  if (after > (224ull << 20)) { std::printf("FAIL: the settled ring should stay near two thresholds\n"); return 1; }
  return 0;
}
"""
with tempfile.TemporaryDirectory() as t:
    src = Path(t) / "ring.cpp"; src.write_text(harness)
    exe = Path(t) / "ring"
    subprocess.run(["g++", "-std=c++20", "-O1", "-Wall", "-fsanitize=address,undefined", str(src), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True)
    print(out.stdout, end="")
    assert out.returncode == 0, out.stdout + out.stderr
print("PASS: the production ring grows with an unsubmitted load and stays bounded when settled")
