#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Lossless Scaling frame generation in KosmicKrisp's present (build 706; src/vulkan/wsi/wsi_common_metal_lsfg.m in the
mesa-kosmickrisp worktree, build/src/mesa-kosmickrisp).

The module, wsi_common_metal_vti.m and tests/host/kk_vt_interp_harness.m are built for this Mac and run on its Metal device with the
check's own shaders; the pixels of the frames made, the pace of the game and the status file are measured. Needs macOS 26 and a
Metal 4 queue; without them the run is skipped, or fails with --require-run. --lsfg-msl <file> also runs the person's own translated
shaders from that file.
"""
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
REQUIRE_RUN = "--require-run" in sys.argv
REAL = sys.argv[sys.argv.index("--lsfg-msl") + 1] if "--lsfg-msl" in sys.argv else None
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-1800:]) if detail and not cond else ""))
    ok = ok and bool(cond)


def skip(what):
    global ok
    if REQUIRE_RUN:
        print("FAIL " + what + " (--require-run)")
        ok = False
    else:
        print("SKIP " + what)


WSI = R / "build/src/mesa-kosmickrisp"


def new_file(name):
    return (WSI / name).read_text()


lsfg_m, lsfg_h = new_file("src/vulkan/wsi/wsi_common_metal_lsfg.m"), new_file("src/vulkan/wsi/wsi_common_metal_lsfg.h")
vti_m, vti_h = new_file("src/vulkan/wsi/wsi_common_metal_vti.m"), new_file("src/vulkan/wsi/wsi_common_metal_vti.h")


def ids(text, name):
    m = re.search(name + r"\s*(?:\{|=\s*\{)(.*?)\};", text, re.S)
    return [int(x) for x in re.findall(r"\d+", m.group(1))] if m else None


shader_ids = sorted(set(ids(lsfg_m, r"static const struct kk_lsfg_ids kk_lsfg_quality") + ids(lsfg_m, r"static const struct kk_lsfg_ids kk_lsfg_performance")))
STAND_IN = """#include <metal_stdlib>
using namespace metal;
struct descriptor {
    const device void *ptr;
    template<typename T> constant T &as() constant { return reinterpret_cast<constant T &>(this->ptr); }
};
kernel void shader_entry(constant descriptor *descriptors [[buffer(0)]], uint3 tid [[thread_position_in_grid]]) {
%s}
"""
GEN = """    texture2d<float> a = descriptors[16].as<texture2d<float>>(), b = descriptors[17].as<texture2d<float>>();
    texture2d<float, access::read_write> o = descriptors[48].as<texture2d<float, access::read_write>>();
    if (tid.x >= o.get_width() || tid.y >= o.get_height()) return;
    o.write(max(a.read(tid.xy), b.read(tid.xy)), tid.xy);
"""


def container(path):
    """The check's own shaders in the file the app writes: "LSFM", version 1, count, then id, thread group, size, text."""
    parts = []
    for i in shader_ids:
        text = (STAND_IN % (GEN if i == 256 else "    (void)descriptors; (void)tid;\n")).encode()
        parts.append(struct.pack("<5I", i, *((16, 16, 1) if i == 256 else (8, 8, 1)), len(text)) + text)
    path.write_bytes(b"LSFM" + struct.pack("<II", 1, len(parts)) + b"".join(parts))


def judge(err, step, n_want, whole=False, phase=True, tol=3.0):
    """The selftest's lines: (good, the wrong ones). A frame made before frame k lies between frames k-1 and k (present id k + 1),
    at its phase (or halfway, phase=False: the check's own shaders know no time); whole: as wide as the bar."""
    W, BAR = 1280, 64
    center = lambda k: 32 + (k * step) % (W - BAR - 64) + BAR / 2 - 0.5
    good, bad = 0, []
    for m in re.finditer(r"selftest: lsfg picture (\d)/(\d) before frame (\d+) bar at (-?[\d.]+), (\d+) wide, bar (\d+), background (\d+)", err):
        i, n, pid, c, wide, hi, lo = int(m[1]), int(m[2]), int(m[3]), float(m[4]), int(m[5]), int(m[6]), int(m[7])
        k = pid - 1
        if k < 2 or center(k - 1) > center(k) or center(k - 2) > center(k - 1):
            continue   # the bar wrapped at the right edge within the history
        want = center(k - 1) + (center(k) - center(k - 1)) * (i / (n + 1) if phase else 0.5)
        fine = abs(c - want) <= tol and hi >= 230 and lo <= 24 and n == n_want and (not whole or abs(wide - BAR) <= 6)
        good += fine
        if not fine: bad.append((pid, i, n, c, round(want, 1), wide, hi, lo))
    return good, bad


with tempfile.TemporaryDirectory(prefix="bcd-kk-lsfg-") as tmp_name:
    tmp = Path(tmp_name)
    for name, text in (("wsi_common_metal_lsfg.m", lsfg_m), ("wsi_common_metal_lsfg.h", lsfg_h), ("wsi_common_metal_vti.m", vti_m),
                       ("wsi_common_metal_vti.h", vti_h)):
        (tmp / name).write_text(text)
    # a real run on this Mac
    mac = subprocess.run(["sw_vers", "-productVersion"], capture_output=True, text=True).stdout.strip() if shutil.which("sw_vers") else ""
    if not mac or int(mac.split(".")[0]) < 26:
        skip(f"the run needs macOS 26 or later (this is {mac or 'not macOS'})")
    else:
        b = [subprocess.run(["xcrun", "clang", "-fno-objc-arc", "-mmacosx-version-min=26.0", "-c", str(tmp / f), "-o", str(tmp / (f + ".o"))],
                            capture_output=True, text=True) for f in ("wsi_common_metal_vti.m", "wsi_common_metal_lsfg.m")]
        b.append(subprocess.run(["xcrun", "clang", "-fobjc-arc", "-mmacosx-version-min=26.0", "-c", str(R / "tests/host/kk_vt_interp_harness.m"),
                                 "-o", str(tmp / "h.o")], capture_output=True, text=True))
        b.append(subprocess.run(["xcrun", "clang", str(tmp / "wsi_common_metal_vti.m.o"), str(tmp / "wsi_common_metal_lsfg.m.o"), str(tmp / "h.o"),
                                 "-framework", "Metal", "-framework", "QuartzCore", "-framework", "CoreVideo", "-framework", "CoreMedia",
                                 "-framework", "VideoToolbox", "-framework", "Foundation", "-o", str(tmp / "kkh")], capture_output=True, text=True))
        check("the module and the harness build for this Mac", all(x.returncode == 0 for x in b), "\n".join(x.stderr for x in b))
        container(tmp / "stand-in.bin")

        def run(name, ctl, args, env=None, msl=None):
            (tmp / f"{name}.ctl").write_text(ctl)
            e = {k: v for k, v in os.environ.items() if not k.startswith(("MADEIRA_", "KKH_"))}
            e.update({"MADEIRA_LSFG_HOST_CTL": str(tmp / f"{name}.ctl"), "MADEIRA_LSFG_HOST_MSL": str(msl or tmp / "stand-in.bin"),
                      "MADEIRA_KK_VTI_SELFTEST": "1", "MADEIRA_VT_PANEL_HZ": "120"})
            e.update(env or {})
            r = subprocess.run([str(tmp / "kkh"), *map(str, args)], capture_output=True, text=True, env=e, timeout=240)
            kv = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l and " " not in l.split("=", 1)[0])
            status = (tmp / f"{name}.ctl.status").read_text() if (tmp / f"{name}.ctl.status").exists() else ""
            return r, kv, dict(l.split("=", 1) for l in status.splitlines() if "=" in l)

        if all(x.returncode == 0 for x in b):
            r1, k1, s1 = run("on", "enabled=1\ngenerated=1\nhz=120\n", [120, 33, -1, 1])
            if k1.get("mtl4") != "1":
                skip("this Mac has no Metal 4 queue")
            else:
                g1, bad1 = judge(r1.stderr, 24, 1)
                check(f"a 30 FPS game on 120 Hz: a frame made for every frame ({g1} of them, {len(bad1)} wrong), made of its two neighbours, "
                      f"presented before the second; the game at its pace ({k1.get('loop_fps')} FPS), every present wait answered",
                      k1.get("stand_ins") == "120" and g1 >= 90 and not bad1 and k1.get("timeouts") == "0" and float(k1.get("loop_fps", "0")) >= 20
                      and k1.get("presented_waits") == k1.get("presents") and "kosmickrisp ready in" in r1.stderr, (bad1[:6], r1.stdout + r1.stderr[-900:]))
                shown = len(re.findall(r"selftest: lsfg picture \d/\d before frame", r1.stderr))
                check(f"build 707: every frame made goes to the app's ring of frames made ({k1.get('made_pushed')} of {shown})",
                      shown > 90 and k1.get("made_pushed") == str(shown), k1)
                check(f"...the status file says so in DXMT's words ({s1.get('state')}, game {s1.get('game')}, generated {s1.get('generated')})",
                      s1.get("state") == "generating" and float(s1.get("generated", "0")) >= 0.85 * float(s1.get("game", "99"))
                      and s1.get("size") == "1280x720" and s1.get("screen") == "120", s1)
                r2, k2, s2 = run("late", "enabled=1\ngenerated=1\nhz=120\n", [120, 50, -1, 1, 150], {"KKH_SRGB": "1"})
                g2, bad2 = judge(r2.stderr, 24, 1)
                check(f"an sRGB swapchain, the GPU 150 ms behind: still a frame for every frame ({g2}, {len(bad2)} wrong), the game at "
                      f"{k2.get('loop_fps')} FPS", g2 >= 90 and not bad2 and float(k2.get("loop_fps", "0")) >= 15 and k2.get("timeouts") == "0"
                      and s2.get("state") == "generating", (bad2[:6], r2.stdout + r2.stderr[-900:]))
                r3, k3, s3 = run("three", "enabled=1\ngenerated=3\nhz=120\n", [80, 50, -1, 1])
                g3, bad3 = judge(r3.stderr, 24, 3, phase=False)
                check(f"three made a frame: three presented before every frame, each made of its two neighbours ({g3}, {len(bad3)} wrong)",
                      g3 >= 150 and not bad3,
                      (bad3[:6], r3.stderr[-900:]))
                r4, k4, s4 = run("off", "enabled=1\ngenerated=1\nhz=120\n", [90, 33, -1, 1], {"KKH_LSFG_OFF_AT": "40"})
                last = max([int(m[1]) for m in re.finditer(r"selftest: lsfg picture \d/\d before frame (\d+)", r4.stderr)] or [0])
                check(f"the control file switched off at frame 40: no frame made after frame {last} (the file is read twice a second), the "
                      f"status says off, the game goes on at {k4.get('loop_fps')} FPS",
                      k4.get("lsfg_off_at") == "40" and 30 < last <= 62 and s4.get("state") == "off" and k4.get("timeouts") == "0"
                      and float(k4.get("loop_fps", "0")) >= 20 and "control: off" in r4.stderr, r4.stdout + r4.stderr[-800:])
                r5, k5, s5 = run("missing", "enabled=1\ngenerated=1\nhz=120\n", [60, 33, -1, 1], msl=tmp / "nothing.bin")
                check("the shaders missing: the status says why, the game goes on at its pace without frames",
                      s5.get("state") == "error" and "translated shaders are not there" in s5.get("message", "") and k5.get("timeouts") == "0"
                      and float(k5.get("loop_fps", "0")) >= 20 and "selftest: lsfg" not in r5.stderr, (s5, k5, r5.stderr[-600:]))
                r6, k6, s6 = run("fast", "enabled=1\ngenerated=1\nhz=60\n", [100, 8, -1, 1])
                check("a game faster than the screen can show twice over: no frames made", "selftest: lsfg" not in r6.stderr
                      and k6.get("timeouts") == "0", r6.stderr[-600:])
                if REAL:
                    r7, k7, s7 = run("real", "enabled=1\ngenerated=1\nhz=120\n", [120, 33, -1, 1], {"KKH_SRGB": "1", "KKH_STEP": "120"}, msl=Path(REAL))
                    g7, bad7 = judge(r7.stderr, 120, 1, whole=True, tol=4.0)
                    check(f"the person's own shaders, the bar moving 120 pixels a frame (it is 64 wide): every frame made lies halfway, whole "
                          f"({g7}, {len(bad7)} wrong; 4 pixels allowed, the motion search loses a little at the picture's edge)",
                          g7 >= 60 and not bad7 and s7.get("state") == "generating", (bad7, r7.stderr[-600:]))
                    r8, k8, s8 = run("real3", "enabled=1\ngenerated=3\nhz=120\n", [80, 50, -1, 1], {"KKH_SRGB": "1", "KKH_STEP": "96"}, msl=Path(REAL))
                    g8, bad8 = judge(r8.stderr, 96, 3, whole=True, tol=4.0)
                    check(f"...three made a frame: at a quarter, a half and three quarters of the way, whole ({g8}, {len(bad8)} wrong)",
                          g8 >= 120 and not bad8, (bad8[:8], r8.stderr[-600:]))


print("PASS: Lossless Scaling in KosmicKrisp" if ok else "FAIL: Lossless Scaling in KosmicKrisp")
sys.exit(0 if ok else 1)
