#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""present-fx (env.MADEIRA_PRESENT_FX = 1, in dxmt/src/winemetal/unix/winemetal_unix.c): winemetal enlarges the picture itself and
frame generation works on the game's resolution. No Metal device, no Wine, no iPhone.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import winemetal_fx_kit as kit   # noqa: E402

if not kit.have_sources():
    print(f"SKIP: no dxmt sources at {kit.SRC} (check out the submodule or set DXMT_SRC_DIR)")
    sys.exit(0)
failures = []


def check(what, cond):
    print(("PASS: " if cond else "FAIL: ") + what)
    if not cond:
        failures.append(what)
    return cond


src = kit.source()
body = kit.body

with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    # ---- 4. the sizes
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
    if not cc:
        print("SKIP: no C compiler for the behaviour parts")
    else:
        pure = src[src.index("/* pfx-pure-begin"):src.index("/* pfx-pure-end */")]
        (t / "pure.c").write_text(r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
''' + pure + r'''
static int fails;
static void expect(int c, const char *m) { printf("%s %s\n", c ? "ok  " : "FAIL", m); if (!c) fails++; }
static int is(int mode, int milli, unsigned sl, unsigned ss, unsigned w, unsigned h, unsigned ew, unsigned eh) {
  unsigned ow = 1, oh = 1;
  madeira_pfx_target(mode, milli, sl, ss, w, h, &ow, &oh);
  return ow == ew && oh == eh;
}
int main(void) {
  int milli = 7;
  expect(is(0, 2000, 2622, 1206, 1408, 648, 1408, 648), "off: the picture's own size");
  expect(is(1, 1500, 2622, 1206, 1408, 648, 2112, 972), "1.5: 1408x648 -> 2112x972");
  expect(is(1, 2000, 0, 0, 1280, 720, 2560, 1440), "2: 1280x720 -> 2560x1440 (no screen size needed)");
  expect(is(1, 1500, 0, 0, 1281, 721, 1922, 1082), "odd sizes come out even, as bcd.cfg's metalfx-upscale makes them (1281x721 at 1.5 -> 1922x1082)");
  expect(is(1, 3000, 0, 0, 1280, 720, 2560, 1440), "a factor over 2 is 2");
  expect(is(1, 1050, 0, 0, 1280, 720, 1280, 720), "a factor under 1.1 is none");
  expect(is(1, 2000, 0, 0, 4200, 2000, 4200, 2000), "nothing over 8192: 4200x2000 at 2 stays");
  expect(is(2, 0, 2622, 1206, 1408, 648, 2620, 1206), "to the screen: 1408x648 on 2622x1206 -> 2620x1206 (the height decides: 1.861)");
  expect(is(2, 0, 2622, 1206, 1280, 720, 2144, 1206), "to the screen: 1280x720 -> 2144x1206 (16:9 keeps its shape)");
  expect(is(2, 0, 2622, 1206, 960, 540, 1920, 1080), "to the screen: at most twice (960x540 -> 1920x1080)");
  expect(is(2, 0, 2622, 1206, 2622, 1206, 2622, 1206), "to the screen: a picture of the screen's size is left alone");
  expect(is(2, 0, 2622, 1206, 2400, 1104, 2400, 1104), "to the screen: under 1.1 (2400x1104) is left alone");
  expect(is(2, 0, 2622, 1206, 648, 1408, 1206, 2620), "to the screen: a portrait picture goes with the screen's short side across");
  expect(is(2, 0, 0, 0, 1280, 720, 1280, 720), "to the screen without a screen size: left alone");
  expect(is(2, 0, 2752, 2064, 1152, 800, 2304, 1600), "to the screen on an iPad (2752x2064): 1152x800 -> 2304x1600, at most twice");
  expect(is(1, 1500, 0, 0, 0, 720, 0, 720), "a size of zero: nothing");
  expect(is(7, 1500, 2622, 1206, 1280, 720, 1280, 720), "a mode that does not exist: nothing");
  expect(madeira_pfx_parse(NULL, &milli) == 0 && madeira_pfx_parse("", &milli) == 0 && madeira_pfx_parse("off", &milli) == 0, "the key: nothing, empty and off are off");
  expect(madeira_pfx_parse("fit", &milli) == 2, "the key: fit is to the screen");
  expect(madeira_pfx_parse("1.5", &milli) == 1 && milli == 1500 && madeira_pfx_parse("2", &milli) == 1 && milli == 2000
         && madeira_pfx_parse("9", &milli) == 1 && milli == 2000, "the key: a factor, at most 2");
  expect(madeira_pfx_parse("1.05", &milli) == 0 && madeira_pfx_parse("abc", &milli) == 0, "the key: under 1.1 or no number is off");
  return fails ? 1 : 0;
}
''')
        b = subprocess.run([cc, "-std=gnu11", "-O1", "-Wall", "-o", str(t / "pure"), str(t / "pure.c")], capture_output=True, text=True)
        if check("the size functions compile on the host", b.returncode == 0):
            r = subprocess.run([str(t / "pure")], capture_output=True, text=True)
            print(r.stdout.rstrip())
            check("the sizes (factor, to the screen, the key's values)", r.returncode == 0)
        else:
            print(b.stderr[-2000:])

    # ---- 3. behaviour, with stand-ins (Objective-C on a Mac)
    if sys.platform != "darwin" or not cc:
        print("SKIP: the behaviour harness is Objective-C and needs a Mac")
    else:
        h = (R / "tests/host/present_fx_harness.m").read_text()
        cut = kit.cut

        def from_line(text, needle, end, lines_before=0):
            """From the start of the line that holds `needle` (or `lines_before` lines earlier) up to and including the first `end` after it."""
            i = text.index(needle)
            a = text.rindex("\n", 0, i) + 1
            for _ in range(lines_before):
                a = text.rindex("\n", 0, a - 1) + 1
            return text[a:text.index(end, i) + len(end)]

        # VideoToolbox interpolation's hooks inside present-fx's code, with its key off
        vti_off = ("static int madeira_vti_want(void) { return 0; }\n"
                   "static int madeira_vti_poll(struct madeira_pfx_layer *e) { (void)e; return 0; }\n"
                   "static int madeira_vti_take(id<MTLCommandBuffer> cb, MadeiraPFXDrawable *px) { (void)cb; (void)px; return 0; }\n")
        parts = {
            "EARLY": from_line(src, "static _Atomic int g_pfx_pending;\n", "static void madeira_pfx_after_commit(id<MTLCommandBuffer> cb);\n", 1),
            "BLOCK_E": from_line(src, "). With MADEIRA_PRESENT_FX=1 winemetal enlarges the\n",
                                 "\n/* madeira-bcd: frame generation, live control: the set of the size before, kept as a spare. */\n")
                       .rsplit("/* madeira-bcd: frame generation", 1)[0],
            "BLOCK_L": vti_off + cut(src, "/* madeira-bcd: present-fx: the layers, their pictures, the scaler and the presents. */\n",
                                     "            atomic_load_explicit(&g_pfx_dropped, memory_order_relaxed));\n}\n"),
            "COMMIT": cut(src, "  [(id<MTLCommandBuffer>)params->handle commit];\n  if (atomic_load_explicit(&g_pfx_pending",
                          "    madeira_pfx_after_commit((id<MTLCommandBuffer>)params->handle);\n"),
            "PRESENT_TOP": cut(src, "  if (madeira_pfx_proxy((id)params->arg) && !g_pfx_tls.deferred) {", "\n  }\n")[:-1],
            "PRESENT_FG": cut(src, "  if (madeira_pfx_proxy((id)params->arg)) {   /* madeira-bcd: present-fx: the picture goes", "\n  }\n")[:-1],
            "PRESENT_AFTER": cut(src, "  struct unixcall_generic_obj_obj_double_noret *params = obj;\n  if (madeira_pfx_proxy((id)params->arg0)) {",
                                 '  madeira_log_present_cadence("presentDrawableAfterMinDuration", params->arg1);\n'),
            "NEXT": cut(src, "  if (madeira_pfx_on()) {   /* madeira-bcd: present-fx: a picture of the game's size",
                        "  params->ret = (obj_handle_t)[(CAMetalLayer *)params->handle nextDrawable];\n"),
            "SETPROPS": cut(src, "    layer.drawableSize = madeira_pfx_layer_size(", "\n"),
            "GETPROPS": cut(src, "  props->drawable_height = layer.drawableSize.height;\n  props->drawable_width = layer.drawableSize.width;\n  madeira_pfx_virtual_size(",
                            "&props->drawable_height);   /* madeira-bcd: present-fx: the size the game's side asked for */\n"),
            "CTL": cut(src, "  case 30: {  /* madeira-bcd: present-fx", "\n    break;\n  }\n"),
        }
        for name, text in parts.items():
            assert h.count(f"/*@{name}@*/") == 1, name
            h = h.replace(f"/*@{name}@*/", text)
        (t / "h.m").write_text(h)
        flags = ["-fno-objc-arc", "-fblocks", "-O1", "-g", "-Wall", "-Wno-unused-function", "-Wno-unused-variable", "-Wno-objc-method-access",
                 "-Wno-incompatible-pointer-types", "-Wno-deprecated-declarations", "-Wno-objc-protocol-method-implementation",
                 "-framework", "Foundation", "-framework", "QuartzCore", "-framework", "Metal", "-framework", "MetalFX", "-framework", "CoreGraphics",
                 # the app's Post-FX engine, weakly imported: absent here
                 "-Wl,-U,_bcd_postfx_is_active", "-Wl,-U,_bcd_postfx_encode"]
        b = subprocess.run([cc, "-x", "objective-c", str(t / "h.m"), "-o", str(t / "h")] + flags, capture_output=True, text=True)
        if check("present-fx's blocks and hook lines compile on the host with the stand-ins", b.returncode == 0):
            for phase, what in ((0, "the key is off"), (1, "upscaling: a factor, to the screen, changed and switched off while the game runs"),
                                (2, "frame generation with a stand-in"), (3, "a lock that never comes free")):
                r = subprocess.run([str(t / "h"), str(phase)], capture_output=True, text=True, timeout=180)
                print(r.stdout.rstrip())
                if r.returncode:
                    print(r.stderr[-1500:])
                check(f"harness phase {phase} ({what})", r.returncode == 0 and "ok  " in r.stdout)
        else:
            print("\n".join(l for l in b.stderr.splitlines() if "error" in l or "Undefined" in l)[:4000])

# ---- 6. the Direct3D 12 runtime
d3d12 = (R / "madeira-d3d12/src/pe/madeira_d3d12.c").read_text()
up = body(d3d12, "static int mad_pfx_upscale(const struct mad_swapchain *s, const char *v, double *f) {")
if cc:
    # the "fit" rule of mad_pfx_upscale, run on the host with a stand-in for MadeiraCtl
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "d.c").write_text(r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned int UINT; typedef uint32_t UINT32; typedef uint64_t UINT64; typedef uintptr_t ULONG_PTR; typedef long LONG;
struct madeira_ctl_args { uint32_t op, ret; uint64_t ptr, len; char name[160]; };
struct mad_swapchain { struct { UINT Width, Height; } desc; };
static uint32_t g_known = 1, g_on, g_long = 2622, g_short = 1206;
static void MadeiraCtl(struct madeira_ctl_args *a) {
  uint32_t *o = (uint32_t *)(uintptr_t)a->ptr;
  if (a->op != 30 || !g_known) return;
  o[0] = g_on; o[3] = g_long; o[4] = g_short; a->ret = 1;
}
static LONG InterlockedIncrement(LONG *v) { return ++*v; }
static void d3d12_log(const char *fmt, ...) { (void)fmt; }
''' + up + r'''
static int fails;
static void expect(int c, const char *m) { printf("%s %s\n", c ? "ok  " : "FAIL", m); if (!c) fails++; }
int main(void) {
  struct mad_swapchain s = { { 1408, 648 } };
  double f = 0.0;
  expect(mad_pfx_upscale(&s, "1.5", &f) == 0 && f == 0.0, "a number: not handled here (the old lines parse it)");
  expect(mad_pfx_upscale(&s, "fit", &f) == 0 && f > 1.8610 && f < 1.8612, "fit: 1408x648 on 2622x1206 is 1.861");
  s.desc.Width = 2622; s.desc.Height = 1206; f = 0.0;
  expect(mad_pfx_upscale(&s, "fit", &f) == 0 && f == 1.0, "fit on a swap chain of the screen's size: 1 (the caller makes no scaler under 1.1)");
  s.desc.Width = 648; s.desc.Height = 1408; f = 0.0;
  expect(mad_pfx_upscale(&s, "fit", &f) == 0 && f > 1.8610 && f < 1.8612, "fit, portrait: the same factor");
  g_long = 0; f = 0.0;
  expect(mad_pfx_upscale(&s, "fit", &f) == 0 && f == 0.0, "fit without a screen size: nothing (strtod then reads 0: no scaler)");
  g_long = 2622; g_on = 1; f = 0.0;
  expect(mad_pfx_upscale(&s, "2", &f) == 1 && mad_pfx_upscale(&s, "fit", &f) == 1, "present-fx on: the swap chain makes no scaler, whatever the value");
  g_known = 0; g_on = 1; f = 0.0;
  expect(mad_pfx_upscale(&s, "2", &f) == 0 && mad_pfx_upscale(&s, "fit", &f) == 0 && f == 0.0, "a winemetal without op 30: everything as before");
  return fails ? 1 : 0;
}
''')
        b = subprocess.run([cc, "-std=gnu11", "-O1", "-Wall", "-Wno-unused-function", "-o", str(t / "d"), str(t / "d.c")], capture_output=True, text=True)
        if check("mad_pfx_upscale compiles on the host", b.returncode == 0):
            r = subprocess.run([str(t / "d")], capture_output=True, text=True)
            print(r.stdout.rstrip())
            check("Direct3D 12: fit, present-fx, an older winemetal", r.returncode == 0)
        else:
            print(b.stderr[-2000:])

# ---- 7. the app
APP = R / "app/Madeira"
if not shutil.which("xcrun"):
    check("xcrun swiftc is here for the Swift part", "--require-swift" not in sys.argv)
else:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "stubs.swift").write_text("""import Foundation
enum BCDSessionTone: Equatable { case normal, soft, good, warm, hot }
struct BCDChoice: Identifiable, Equatable { var id: String; var title: String }
struct BCDMenuRow: Identifiable, Equatable {
    enum Kind: Equatable { case toggle(Bool); case choice([BCDChoice], selected: String); case note(BCDSessionTone) }
    var id: String; var title: String; var detail: String? = nil; var symbol: String? = nil; var kind: Kind
}
struct BCDMenuSection: Identifiable, Equatable { var id: String; var title: String? = nil; var rows: [BCDMenuRow] }
""")
        shutil.copy(R / "tests/host/bcd_present_fx_checks.swift", t / "main.swift")
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(t / "run"), str(t / "main.swift"), str(t / "stubs.swift"),
                            str(APP / "BCDPresentFX.swift")], capture_output=True, text=True)
        if check("BCDPresentFX.swift and its harness compile on the host", r.returncode == 0):
            r = subprocess.run([str(t / "run")], capture_output=True, text=True)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL"):
                    print(line)
            check(f"the Swift harness: {sum(1 for l in r.stdout.splitlines() if l.startswith('PASS'))} checks, none failing",
                  r.returncode == 0 and "ALL PASS" in r.stdout)
        else:
            print((r.stdout + r.stderr)[-2500:])

print("FAILED: present-fx" if failures else "PASS: present-fx")
sys.exit(1 if failures else 0)
