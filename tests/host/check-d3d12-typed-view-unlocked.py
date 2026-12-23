#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""typed-view-unlocked = 1 (build 657, off unless set; madeira-d3d12/src/pe/madeira_d3d12.c, mad_typed_buffer_view).

A typed buffer view is a Metal texture buffer. BCD made it while it held the device's one view lock, so threads that create
views make them one at a time. The Last of Us Part I (the owner's log of 2026-11-12 19:48, build 656) re-creates its 6-20 MB
frame buffers every frame and makes 64 to over 1,000 views on each from six job threads while they record: 20,000 to 58,000
views a second in play; "[xp-api] CS contended 22-63k/s ... wait 0.9-1.3 s per second", and 93 % of the sampled contended
enters are on that lock ("[xp-api-cs]": device + 0x43a8, beside the device's live_lock at + 0x78 and fence_lock at
+ 0x44c8).
With the switch a plain view has its texture made with the lock released; the lock is taken again, the view is looked up
once more, and a view another thread made meanwhile wins.
"""
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:1500])


SRC = (R / "madeira-d3d12/src/pe/madeira_d3d12.c").read_text()

# --- the source ---------------------------------------------------------------
shape = SRC[SRC.index("/* tv-unlocked-test:begin */"):SRC.index("/* tv-unlocked-test:end */")]


def locked_shape(size, shared, pf, bytes_, byte_off, num, uav, al=64):
    aligned = byte_off & ~(al - 1)
    elem_off = (byte_off - aligned) // bytes_
    width = num + elem_off
    cut = 0
    if aligned >= size:
        return None
    if aligned + width * bytes_ > size:
        width = (size - aligned) // bytes_
        cut = 1
    if not width:
        return None
    if width > (1 << 28):
        width = 1 << 28
        cut = 1
    return (aligned, width * bytes_, width, 3 if uav else 1, 1 if shared else 2, pf, cut)


# --- on the host ---------------------------------------------------------------
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if cc:
    prog = r'''
#include <stdio.h>
#include <string.h>
#include <stdint.h>
typedef uint64_t UINT64; typedef unsigned int UINT;
enum WMTPixelFormat { WMTPixelFormatInvalid = 0 };
enum { WMTTextureTypeTextureBuffer = 9 };
enum { WMTTextureUsageShaderRead = 1, WMTTextureUsageShaderWrite = 2 };
enum { WMTResourceStorageModeShared = 1, WMTResourceStorageModePrivate = 2 };
struct WMTTextureInfo { int pixel_format; uint32_t width, height, depth, array_length; int type; uint32_t mipmap_level_count, sample_count;
                        int usage, options; uint64_t gpu_resource_id; };
''' + shape.replace("(enum WMTPixelFormat)pf", "(int)pf") + r'''
int main(void) {
    char line[256];
    while (fgets(line, sizeof line, stdin)) {
        unsigned long long size, off, num; int shared, pf, bytes, uav, cut = 0; struct WMTTextureInfo ti; UINT64 aligned = 0, bpr = 0;
        if (sscanf(line, "%llu %d %d %d %llu %llu %d", &size, &shared, &pf, &bytes, &off, &num, &uav) != 7) continue;
        if (!mad_tv_plain_shape(size, shared, (UINT)pf, (UINT)bytes, off, num, uav, 64, &ti, &aligned, &bpr, &cut)) { printf("none\n"); continue; }
        printf("%llu %llu %u %d %d %d %d %u %u %u %d %u %u\n", (unsigned long long)aligned, (unsigned long long)bpr, ti.width, ti.usage,
               ti.options, ti.pixel_format, cut, ti.height, ti.depth, ti.array_length, ti.type, ti.mipmap_level_count, ti.sample_count);
    }
    return 0;
}
'''
    rnd = random.Random(657)
    cases = []
    sizes = [16, 64, 4096, 65536, 6291456, 13631488, 19922944, 67174400, 1040187392, (1 << 28) + 64, (1 << 32) + 4096]
    for _ in range(200000):
        size = rnd.choice(sizes) if rnd.random() < 0.8 else rnd.randrange(1, 1 << 33)
        bytes_ = rnd.choice([1, 2, 4, 8, 16])
        first = rnd.randrange(0, size // bytes_ + 8) if rnd.random() < 0.9 else rnd.randrange(0, 1 << 34)
        num = rnd.choice([0, 1, 3, 16, 255, 256, 1572864, 5597866, size // bytes_, 1 << 28, (1 << 28) + 1, rnd.randrange(0, 1 << 30)])
        cases.append((size, rnd.randrange(2), rnd.choice([53, 70, 73, 125]), bytes_, first * bytes_, num, rnd.randrange(2)))
    # the game's own views (the log's census): whole-buffer views of its frame buffers and of the 992 MB upload buffer
    cases += [(18874368, 1, 125, 16, 0, 1179648, 0), (1040187392, 1, 13, 1, 0, 1040187392, 0), (13631488, 0, 53, 4, 13631484, 1, 0),
              (64, 0, 53, 4, 64, 1, 0), (64, 0, 53, 4, 60, 4, 1), (4096, 1, 53, 4, 4092, 0, 0)]
    with tempfile.TemporaryDirectory() as td:
        src = pathlib.Path(td) / "t.c"
        src.write_text(prog)
        exe = pathlib.Path(td) / "t"
        r = subprocess.run([cc, "-O1", "-Wall", "-Wno-unused-function", "-o", str(exe), str(src)], capture_output=True, text=True)
        check("the shape helper compiles on the host from the source", r.returncode == 0, r.stderr[-1500:])
        if r.returncode == 0:
            inp = "".join("%d %d %d %d %d %d %d\n" % c for c in cases)
            out = subprocess.run([str(exe)], input=inp, capture_output=True, text=True).stdout.splitlines()
            bad = []
            none = 0
            for c, line in zip(cases, out):
                want = locked_shape(*c)
                if want is None:
                    none += 1
                    if line != "none":
                        bad.append((c, line, want))
                    continue
                g = line.split()
                if g == ["none"] or [int(x) for x in g[:7]] != list(want) or g[7:] != ["1", "1", "1", "9", "1", "1"]:
                    bad.append((c, line, want))
            check("the unlocked path's texture is the locked path's for %d ranges (%d of them have no view on either path)"
                  % (len(cases), none), len(out) == len(cases) and not bad and 0 < none < len(cases), bad[:3])
            cut = sum(1 for c in cases if locked_shape(*c) and locked_shape(*c)[2] == 1 << 28)
            ends = sum(1 for c in cases if locked_shape(*c) and locked_shape(*c)[6] and locked_shape(*c)[2] != 1 << 28)
            check("...among them views cut at Metal's 2^28-texel width and views cut at the end of their buffer (the cut flag is the same too)",
                  cut > 100 and ends > 100, (cut, ends))
else:
    print("note: no host C compiler; the shape was not run")


print("PASS: d3d12-typed-view-unlocked" if ok else "FAILED: d3d12-typed-view-unlocked")
sys.exit(0 if ok else 1)
