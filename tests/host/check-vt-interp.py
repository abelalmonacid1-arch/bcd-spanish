#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The VideoToolbox frame interpolation experiment (its block in dxmt/src/winemetal/unix/winemetal_unix.c, and the app side). No
iPhone, no GPU, no model.
"""
from pathlib import Path
import os
import re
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


APP = R / "app/Madeira"
src = kit.source()
block = src[src.rindex("/* madeira-bcd: vt-interp (", 0, src.index("). An experiment, inert unless MADEIRA_VT_INTERP")):src.index("static NTSTATUS\n_MTLCommandBuffer_presentDrawable(void *obj) {")]

with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
    # ---- 3. the plain functions
    if not cc:
        print("SKIP: no C compiler for the behaviour parts")
    else:
        pure = src[src.index("/* vti-pure-begin"):src.index("/* vti-pure-end */")]
        (t / "pure.c").write_text(r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
''' + pure + r'''
static int fails;
static void expect(int c, const char *m) { printf("%s %s\n", c ? "ok  " : "FAIL", m); if (!c) fails++; }
static int near(double a, double b) { return fabs(a - b) < 1e-9; }
int main(void) {
  unsigned f1[3] = { MADEIRA_VTI_420V, MADEIRA_VTI_BGRA, MADEIRA_VTI_420F }, f2[2] = { MADEIRA_VTI_420V, MADEIRA_VTI_420F }, f3[1] = { 0x78343230u };
  int linear = 7;
  char four[8];
  expect(madeira_vti_parse(NULL) == 0 && madeira_vti_parse("") == 0 && madeira_vti_parse("0") == 0 && madeira_vti_parse("on") == 0, "the key: nothing, empty, 0 and words are off");
  expect(madeira_vti_parse("1") == 1 && madeira_vti_parse("3") == 3 && madeira_vti_parse("2") == 0 && madeira_vti_parse("4") == 0 && madeira_vti_parse("-1") == 0, "the key: 1 or 3 pictures, nothing else");
  expect(madeira_vti_count(1, 1.0 / 30, 120, 0) == 1 && madeira_vti_count(1, 1.0 / 60, 120, 0) == 1 && madeira_vti_count(1, 1.0 / 62, 120, 0) == 1, "one picture: a game at 30, 60 or 62 on a 120 Hz screen gets it");
  expect(madeira_vti_count(1, 1.0 / 70, 120, 0) == 0 && madeira_vti_count(1, 1.0 / 120, 120, 0) == 0 && madeira_vti_count(1, 1.0 / 60, 60, 0) == 0, "a game at 70 or 120 on 120 Hz, or at 60 on 60 Hz: none (the screen cannot show twice as many)");
  expect(madeira_vti_count(1, 1.0 / 30, 60, 0) == 1 && madeira_vti_count(1, 1.0 / 40, 60, 0) == 0, "a 60 Hz screen: a game at 30 gets one, at 40 none");
  expect(madeira_vti_count(3, 1.0 / 30, 120, 0) == 3 && madeira_vti_count(3, 1.0 / 31, 120, 0) == 3 && madeira_vti_count(3, 1.0 / 20, 120, 0) == 3, "three pictures: a game at 20, 30 or 31 on 120 Hz gets all three");
  expect(madeira_vti_count(3, 1.0 / 40, 120, 0) == 1 && madeira_vti_count(3, 1.0 / 60, 120, 0) == 1 && madeira_vti_count(3, 1.0 / 30, 60, 0) == 1, "three asked for, but only room for one more (40 or 60 on 120 Hz, 30 on 60 Hz): the middle one");
  expect(madeira_vti_count(3, 1.0 / 90, 120, 0) == 0, "three asked for at 90 on 120 Hz: none");
  expect(madeira_vti_count(1, 1.0 / 30, 120, 1) == 0 && madeira_vti_count(3, 1.0 / 30, 120, 2) == 0, "a frame that finds another waiting at the worker gets none (the worker catches up first)");
  expect(madeira_vti_count(1, 1.0 / 30, 0, 0) == 1 && madeira_vti_count(1, 1.0 / 60, 0, 0) == 0, "a screen whose rate is not known counts as 60 Hz");
  expect(madeira_vti_count(0, 1.0 / 30, 120, 0) == 0 && madeira_vti_count(1, 0.0, 120, 0) == 0 && madeira_vti_count(1, -1.0, 120, 0) == 0, "nothing asked for, or no frame time yet: none");
  expect(near(madeira_vti_offset(1, 1, 0.032), 0.0) && near(madeira_vti_offset(2, 1, 0.032), 0.016), "one picture: it goes out first, the game's frame half a frame later");
  expect(near(madeira_vti_offset(1, 3, 0.032), 0.0) && near(madeira_vti_offset(2, 3, 0.032), 0.008) && near(madeira_vti_offset(3, 3, 0.032), 0.016)
         && near(madeira_vti_offset(4, 3, 0.032), 0.024), "three pictures: a quarter of a frame apart, the game's frame last");
  expect(near(madeira_vti_offset(9, 3, 0.032), 0.024) && near(madeira_vti_offset(1, 0, 0.032), 0.0) && near(madeira_vti_offset(0, 3, 0.032), 0.0), "numbers out of range do no harm");
  expect(madeira_vti_pick(f1, 3) == MADEIRA_VTI_BGRA && madeira_vti_pick(f2, 2) == MADEIRA_VTI_420F && madeira_vti_pick(f2, 1) == MADEIRA_VTI_420V
         && madeira_vti_pick(f3, 1) == 0 && madeira_vti_pick(f1, 0) == 0, "the pixel format: BGRA before 4:2:0 full range before video range; none of them is none");
  expect(madeira_vti_layer_format(80, &linear) && linear == 0 && madeira_vti_layer_format(81, &linear) && linear == 1
         && madeira_vti_layer_format(70, &linear) && linear == 0 && madeira_vti_layer_format(71, &linear) && linear == 1, "the four 8-bit layer formats are handled; the sRGB ones read as linear");
  expect(!madeira_vti_layer_format(115, &linear) && !madeira_vti_layer_format(94, &linear) && !madeira_vti_layer_format(0, &linear), "16-bit float, 10-bit and nothing are not");
  expect(!strcmp(madeira_vti_fourcc(MADEIRA_VTI_BGRA, four), "BGRA") && !strcmp(madeira_vti_fourcc(MADEIRA_VTI_420F, four), "420f")
         && !strcmp(madeira_vti_fourcc(MADEIRA_VTI_420V, four), "420v") && !strcmp(madeira_vti_fourcc(7, four), "????"), "a pixel format's four letters; bytes that are no letters read as ?");
  expect(madeira_vti_bar_x(0, 640, 40, 20) == 20 && madeira_vti_bar_x(10, 640, 40, 20) == 220 && madeira_vti_bar_x(27, 640, 40, 20) == 560
         && madeira_vti_bar_x(28, 640, 40, 20) == 20 && madeira_vti_bar_x(3, 8, 40, 20) == 20, "the test picture's bar moves a step a frame, wraps before the edge, and survives a tiny picture");
  return fails ? 1 : 0;
}
''')
        b = subprocess.run([cc, "-std=gnu11", "-O1", "-Wall", "-o", str(t / "pure"), str(t / "pure.c")], capture_output=True, text=True)
        if check("the plain functions compile on the host", b.returncode == 0):
            r = subprocess.run([str(t / "pure")], capture_output=True, text=True)
            print(r.stdout.rstrip())
            check("the key, the number of pictures, their times, the pixel format", r.returncode == 0)
        else:
            print(b.stderr[-2000:])

    # ---- 4. behaviour, with stand-ins (Objective-C on a Mac)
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

        # present-fx's code as winemetal_unix.c has it, with the experiment's hook lines and their declarations
        decl = src[src.rindex("/* madeira-bcd: vt-interp (", 0, src.index("what present-fx's code below asks the VideoToolbox experiment */\n")):
                   src.index("/* madeira-bcd: present-fx: the layers, their pictures, the scaler and the presents. */\n")]
        parts = {
            "EARLY": from_line(src, "static _Atomic int g_pfx_pending;\n", "static void madeira_pfx_after_commit(id<MTLCommandBuffer> cb);\n", 1),
            "BLOCK_E": from_line(src, "). With MADEIRA_PRESENT_FX=1 winemetal enlarges the\n",
                                 "\n/* madeira-bcd: frame generation, live control: the set of the size before, kept as a spare. */\n")
                       .rsplit("/* madeira-bcd: frame generation", 1)[0],
            "BLOCK_L": decl + cut(src, "/* madeira-bcd: present-fx: the layers, their pictures, the scaler and the presents. */\n",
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
        h = h[:h.index("int main(int argc, char **argv) {")]
        mine = (R / "tests/host/vt_interp_harness.m").read_text()
        prelude = mine[mine.index("//@@PRELUDE"):mine.index("//@@AFTER")]
        after_block = mine[mine.index("//@@AFTER"):mine.index("//@@TESTS")]
        tests = mine[mine.index("//@@TESTS"):]
        spot = "// The four thunks, cut down to the old behaviour plus the script's own hook lines.\n"
        assert h.count(spot) == 1
        made_stub = "static void madeira_made_note(unsigned n) { (void)n; }   /* the HUD's count of frames made: not part of this check */\n"
        h = h.replace(spot, prelude + made_stub + block + after_block + spot)
        # present-fx's stand-ins, for two threads and for passes: where a pass draws to, command buffers numbered atomically, and
        # the recorded operations printed with a failing check
        for a, b in (
            ('- (void)setFragmentTexture:(id)t atIndex:(NSUInteger)i { (void)i; op(@"%@: bilinear from %@", self.cb.name, texname(t)); }',
             '- (void)setFragmentTexture:(id)t atIndex:(NSUInteger)i { if (self.target) op(@"%@: pass %@ -> %@", self.cb.name, texname(t), texname(self.target)); '
             'else op(@"%@: bilinear from %@", self.cb.name, texname(t)); }'),
            ('- (id)renderCommandEncoderWithDescriptor:(id)d { (void)d; return [self enc]; }',
             '- (id)renderCommandEncoderWithDescriptor:(id)d { FakeEncoder *e = [self enc]; id t = [[[d colorAttachments] objectAtIndexedSubscript:0] texture]; '
             'e.target = g_vti_passes ? t : nil; return e; }'),
            ('@property (nonatomic, assign) FakeCommandBuffer *cb;\n@end',
             '@property (nonatomic, assign) FakeCommandBuffer *cb;\n@property (nonatomic, assign) id target;\n@end\nstatic int g_vti_passes;'),
            ('cb.name = [NSString stringWithFormat:@"own%d", ++g_cb_number];', 'cb.name = [NSString stringWithFormat:@"own%d", __sync_add_and_fetch(&g_cb_number, 1)];'),
            (r'static void expect(int ok, const char *what) { printf("%s %s\n", ok ? "ok  " : "FAIL", what); if (!ok) g_fails++; }',
             'static NSString *ops_text(void);\n'
             r'static void expect(int ok, const char *what) { printf("%s %s\n", ok ? "ok  " : "FAIL", what); if (!ok) { g_fails++; printf("     ops: %s\n", ops_text().UTF8String); } }'),
        ):
            assert h.count(a) == 1, a[:60]
            h = h.replace(a, b)
        (t / "h.m").write_text(h + tests)
        flags = ["-fno-objc-arc", "-fblocks", "-O1", "-g", "-Wall", "-Wno-unused-function", "-Wno-unused-variable", "-Wno-objc-method-access",
                 "-Wno-incompatible-pointer-types", "-Wno-deprecated-declarations", "-Wno-objc-protocol-method-implementation",
                 "-Wno-unguarded-availability-new", "-DMADEIRA_VTI_AVAILABLE=1",
                 "-framework", "Foundation", "-framework", "QuartzCore", "-framework", "Metal", "-framework", "MetalFX", "-framework", "CoreGraphics",
                 "-framework", "CoreVideo", "-framework", "CoreMedia", "-framework", "IOSurface", "-framework", "VideoToolbox",
                 # the app's Post-FX engine, weakly imported: absent here
                 "-Wl,-U,_bcd_postfx_is_active", "-Wl,-U,_bcd_postfx_encode"]
        b = subprocess.run([cc, "-x", "objective-c", str(t / "h.m"), "-o", str(t / "h")] + flags, capture_output=True, text=True)
        if check("the experiment's block and hook lines compile on the host with the stand-ins", b.returncode == 0):
            for phase, what in ((0, "the key is not set"), (1, "the key without present-fx"), (2, "one picture: the whole life of a session"),
                                (3, "three pictures, 4:2:0 buffers, an sRGB layer, MetalFX upscaling"), (4, "what VideoToolbox or the picture do not allow"),
                                (5, "the device probe")):
                r = subprocess.run([str(t / "h"), str(phase)], capture_output=True, text=True, timeout=300)
                print("\n".join(l for l in r.stdout.splitlines() if l.startswith(("ok  ", "FAIL", "     "))))
                if r.returncode:
                    print(r.stderr[-1500:])
                check(f"harness phase {phase} ({what})", r.returncode == 0 and "ok  " in r.stdout and "FAIL" not in r.stdout)
        else:
            print("\n".join(l for l in b.stderr.splitlines() if "error" in l or "Undefined" in l)[:4000])

    # ---- 5. compiles for iOS; the shaders compile
    ran, ok_c, err = kit.compile_ios()
    if not ran:
        print("SKIP: no iOS SDK (xcrun) or no dxmt/include for the compile part")
    else:
        if not check("winemetal_unix.c compiles for iOS arm64", ok_c):
            print("\n".join(l for l in err.splitlines() if "error" in l)[:3000])
        check("no compiler warning names the experiment (availability included: every VideoToolbox call is inside its iOS 26 test)",
              not any(("vti" in l or "VTI" in l or "VTFrame" in l or "VTLowLatency" in l or "CVPixelBuffer" in l) for l in err.splitlines() if "warning" in l))
    metal = subprocess.run(["xcrun", "-sdk", "iphoneos", "-f", "metal"], capture_output=True, text=True) if shutil.which("xcrun") else None
    if not metal or metal.returncode:
        print("SKIP: no Metal compiler (xcrun metal) for the shader part")
    else:
        for name in ("g_vti_msl", "g_pfx_msl"):
            a = src.index(f"static const char *{name} =")
            text = re.sub(r"/\*.*?\*/", "", src[a:src.index(";\n", a)])
            shader = "".join(bytes(m, "utf-8").decode("unicode_escape") for m in re.findall(r'"((?:[^"\\]|\\.)*)"', text))
            (t / f"{name}.metal").write_text(shader)
            c = subprocess.run(["xcrun", "-sdk", "iphoneos", "metal", "-c", str(t / f"{name}.metal"), "-o", str(t / f"{name}.air")], capture_output=True, text=True)
            if not check(f"the shader source {name} compiles with the Metal compiler (iOS), without a warning", c.returncode == 0 and "warning" not in c.stderr):
                print(c.stderr[-2000:])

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
        shutil.copy(R / "tests/host/bcd_vt_interp_checks.swift", t / "main.swift")
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(t / "run"), str(t / "main.swift"), str(t / "stubs.swift"),
                            str(APP / "BCDVTInterp.swift")], capture_output=True, text=True)
        if check("BCDVTInterp.swift and its harness compile on the host", r.returncode == 0):
            r = subprocess.run([str(t / "run")], capture_output=True, text=True)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL"):
                    print(line)
            check(f"the Swift harness: {sum(1 for l in r.stdout.splitlines() if l.startswith('PASS'))} checks, none failing",
                  r.returncode == 0 and "ALL PASS" in r.stdout)
        else:
            print((r.stdout + r.stderr)[-2500:])

print("FAILED: vt-interp" if failures else "PASS: vt-interp")
sys.exit(1 if failures else 0)
