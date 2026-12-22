#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The frames frame generation made, counted apart from the game's (build 707): the in-game HUD's "15+15".

Every frame generator BCD has shows frames of its own besides the game's: Apple's VideoToolbox interpolation (winemetal's for a
DirectX game, KosmicKrisp's for a Vulkan one), Lossless Scaling (DXMT's Direct3D 11 swap chain, the Direct3D 12 bridge,
KosmicKrisp's present) and MetalFX frame interpolation (winemetal). Checks:
  1. the app: a second ring for them (BCDFrameRing.c: bcd_frame_made_push_n, exported by name), the HUD reads it next to the frame
     ring and writes its rate after the game's ("15+15"; the ring's and the rules' own tests are tests/host/check-bcd-hud.py's), the
     [hud] log line gets made=, the [session] line made= (the frames made that session; frames, avg and the lows stay the game's);
  2. winemetal (dxmt/src/winemetal/unix/winemetal_unix.c): MadeiraCtl op 31 marks only the calling thread's next present, which then
     goes into the ring of frames made instead of the frame ring; VideoToolbox's and MetalFX's pictures are counted where they are
     shown; the 32-bit forwarder passes op 31 (no pointer); the helpers and the present counter's lines compile;
  3. DXMT (build/src/dxmt-d3d11-src): only Lossless Scaling's two presents of generated frames carry the mark, the encode thread sends
     op 31 right before such a present and nowhere else;
  4. the Direct3D 12 bridge sends op 31 right before the present of each generated frame and nowhere else;
  5. KosmicKrisp (build/src/mesa-kosmickrisp, wsi_common_metal_vti.m): every picture shown goes to the app's ring, found in the process (its runtime count is
     tests/host/check-kk-vt-interp.py's and tests/host/check-kk-lsfg.py's);
  6. the build runs this check.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-1500:]) if detail and not cond else ""))
    ok = ok and bool(cond)


def code(text):
    """Without comments (C and Swift)."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def block(text, start):
    i = text.index(start)
    depth, j = 0, text.index("{", i)
    while True:
        c = text[j]
        depth += c == "{"
        depth -= c == "}"
        j += 1
        if depth == 0:
            return text[i:j]


# 1. the app
ring_h, ring_c = (APP / "BCDFrameRing.h").read_text(), (APP / "BCDFrameRing.c").read_text()
check("the ring of frames made: its own slots and head, the same drain as the frame ring's, nothing of the game's statistics",
      "static _Atomic uint64_t g_made_ring[RING_SIZE];" in ring_c and "return ring_drain(g_made_ring, &g_made_head, reader, out, max, lost);" in ring_c
      and "return ring_drain(g_ring, &g_head, reader, out, max, lost);" in ring_c
      and all(w not in block(ring_c, "BCD_FR_EXPORT void bcd_frame_made_push_at(uint64_t t) {") for w in ("g_hist", "g_prev", "g_head", "bcd_pause_gate_pass")))
check("bcd_frame_made_push_n is exported by name (KosmicKrisp finds it in the process) and kept by the linker",
      "#define BCD_FR_EXPORT __attribute__((used, visibility(\"default\")))" in ring_c and "BCD_FR_EXPORT void bcd_frame_made_push_n(uint32_t count) {" in ring_c
      and "void bcd_frame_made_push_n(uint32_t count);" in ring_h)
exports = [l.strip() for l in (APP / "madeira-exports.txt").read_text().splitlines() if l.strip() and not l.startswith("#")]
check("the app exports it (its exported-symbols list puts it in the export trie; build 707's IPA lacked it, so KosmicKrisp's dlsym found nothing)",
      "_bcd_frame_made_push_n" in exports)
live = code((APP / "BCDHUDLive.swift").read_text())
check("the HUD drains both rings, keeps the frames made apart and passes their rate on",
      "bcd_frame_made_drain(&madeReader, &buffer, UInt32(buffer.count), &lost)" in live and "d.madeFps = BCDFrameMath.fps(made, now: now)" in live
      and "madeReader = bcd_frame_made_reader_start()" in block(live, "func start() {") and "made.removeAll()" in block(live, "func stop() {"))
check("the HUD's warning and calm colours go by every frame shown; the [hud] line gets made=",
      "let shown = BCDHUDRules.shownFps(d)" in live and "BCDHUDRules.rateTone(d)" in live
      and 'if d.madeFps >= 0.5 { parts.append(String(format: "made=%.0f", d.madeFps)) }' in live)
core = code((APP / "BCDHUDCore.swift").read_text())
check("every layout writes the rate through BCDHUDRules.rate (\"15+15\"), none of them the game's number alone",
      core.count("BCDHUDRules.rate(d)") >= 6 and 'String(format: "%.0f FPS", d.fps)' not in core and "fpsTone(d.fps," not in core)
session = (APP / "BCDSessionCore.swift").read_text()
check("the [session] line: made= before the game's name, only when frames were made; the recorder counts the session's",
      'if made > 0 { parts.append("made=\\(made)") }' in session
      and session.index('parts.append("made=') < session.index('parts.append("game="')
      and "madeAtStart = bcd_frame_made_count()" in (APP / "BCDSessionRecorderLive.swift").read_text())

# 2. winemetal
wm = (R / "dxmt/src/winemetal/unix/winemetal_unix.c").read_text()
MARKER = "madeira-bcd frames made"
helpers = wm[wm.index("static __thread int t_madeira_made_next;\n"):]
helpers = helpers[:helpers.index("\n}\n", helpers.index("static void madeira_made_note(unsigned n) {")) + 3]
ring = ("    extern void bcd_frame_ring_push(void) __attribute__((weak_import));\n"
        "    if (madeira_made_next_take())   /* " + MARKER + ": a frame frame generation made (op 31), not the game's */\n"
        "      madeira_made_note(1);\n    else if (bcd_frame_ring_push)\n      bcd_frame_ring_push();\n")
ctl = wm[wm.index("  case 31:    /* " + MARKER):]
ctl = ctl[:ctl.index("    break;\n") + len("    break;\n")]
check("op 31 sets the calling thread's mark and nothing else",
      ctl.endswith("*/\n    t_madeira_made_next = 1;\n    a->ret = 1;\n    break;\n") and "static __thread int t_madeira_made_next;" in helpers)
check("the present counter: a marked present goes into the ring of frames made, every other one into the frame ring as before",
      ring in wm and wm.count("bcd_frame_ring_push();") == 1
      and "if (madeira_made_next_take())" in block(wm, "static inline void madeira_log_present_cadence(const char *path, double after) {")
      and wm.index("t_madeira_made_next") < wm.index("static inline void madeira_log_present_cadence(const char *path, double after) {"))
check("VideoToolbox's pictures are counted where they are counted as shown, MetalFX's after its interpolated frame was presented",
      "        atomic_fetch_add_explicit(&g_vti.generated, (unsigned long long)shown, memory_order_relaxed);\n"
      "        madeira_made_note((unsigned)shown);" in wm
      and "  g_fg.generated++;\n  madeira_made_note(1);   /* " + MARKER + ": MetalFX's interpolated frame, shown */\n" in wm)
check("the 32-bit forwarder passes op 31 (it carries no pointer), and only it besides op 7",
      "  if (a && a->op == 7) return _madeira_ctl(args);\n  if (a && a->op == 31) return _madeira_ctl(args);   /* " + MARKER + ": no pointer in it */\n" in wm
      and wm.count("return _madeira_ctl(args);") == 2)
check("the call into the app is a weak import, as the frame ring's",
      "extern void bcd_frame_made_push_n(uint32_t count) __attribute__((weak_import));" in helpers and "if (n && bcd_frame_made_push_n)" in helpers)
with tempfile.TemporaryDirectory(prefix="bcd-made-") as t:
    snippet = helpers + "void f(void) {\n  {\n" + ring + "  }\n}\n"
    (Path(t) / "s.c").write_text("#include <stdint.h>\n" + snippet)
    cc = subprocess.run(["cc", "-fsyntax-only", "-Wall", "-Werror", "-Wno-unused-function", str(Path(t) / "s.c")], capture_output=True, text=True)
    check("the helpers and the present counter's lines compile as C", cc.returncode == 0, cc.stderr)

# 3. DXMT
D11 = R / "build/src/dxmt-d3d11-src"
swap_src = (D11 / "src/d3d11/d3d11_swapchain.cpp").read_text()
cpp_src = (D11 / "src/dxmt/dxmt_context.cpp").read_text()
hpp_src = (D11 / "src/dxmt/dxmt_context.hpp").read_text()
marked = [l for l in swap_src.splitlines() if "ctx.present(" in l and ", true);" in l]
check("only Lossless Scaling's two presents of generated frames pass the mark (the game's own present is not touched)",
      marked == ["            ctx.present(dst, presenter, vsync_duration, meta, true);   /* " + MARKER + ": a generated frame */",
                 "            ctx.present(src, presenter, vsync_duration, meta, true);   /* " + MARKER + ": a generated frame */"]
      and all("state.metadata" not in l for l in marked)
      and swap_src.count("ctx.present(") == 4)
flush_new = cpp_src[cpp_src.index("      if (drawable && data->madeira_made) {"):]
flush_new = flush_new[:flush_new.index("      data->~PresentData();")]
check("the encode thread sends op 31 right before the present of a marked frame, and only of a drawable it presents",
      flush_new.index("if (drawable && data->madeira_made) {") < flush_new.index("made_args.op = 31;") < flush_new.index("MadeiraCtl(&made_args);")
      < flush_new.index("      if (drawable)\n        cmdbuf.presentDrawable(drawable);") and cpp_src.count("made_args.op = 31;") == 1
      and 'WARN("[frames-made] madeira-bcd: ' in flush_new)
check("the mark defaults to false: every other present is encoded as before",
      "  bool madeira_made = false;   /* " + MARKER in hpp_src and "bool madeira_made = false);   /* " + MARKER + " */" in hpp_src
      and "  encoder_info->madeira_made = madeira_made;" in cpp_src)

# 4. the Direct3D 12 bridge
d12 = code((R / "madeira-d3d12/src/pe/madeira_d3d12.c").read_text())
show = block(d12, "static void mad_lsfg_show(struct mad_swapchain *s, struct lsfg_bridge_frame *lf, UINT n, UINT w, UINT h) {")
check("the Direct3D 12 bridge sends op 31 right before each generated frame's present, and nowhere else",
      d12.count("made.op = 31;") == 1 and show.index("made.op = 31;") < show.index("MadeiraCtl(&made);") < show.index("MTLCommandBuffer_presentDrawable(cb, dr);"))

# 5. KosmicKrisp
vti = (R / "build/src/mesa-kosmickrisp/src/vulkan/wsi/wsi_common_metal_vti.m").read_text()
check("KosmicKrisp: every picture shown (VideoToolbox's or Lossless Scaling's) goes to the app's ring, found in the process once",
      '   dispatch_once(&once, ^{ push = (void (*)(uint32_t))dlsym(RTLD_DEFAULT, "bcd_frame_made_push_n"); });' in vti
      and "         kk_vti_made((unsigned)shown);" in vti
      and vti.index("         atomic_fetch_add_explicit(&g_kk_vti.generated, (unsigned long long)shown, memory_order_relaxed);")
      < vti.index("         kk_vti_made((unsigned)shown);"))

# 6. the build
wf = (R / "build/obj/build-definition.txt").read_text()
check("the build runs this check", "python3 tests/host/check-frames-made.py" in wf)

print("PASS: frames made" if ok else "FAIL: frames made")
sys.exit(0 if ok else 1)
