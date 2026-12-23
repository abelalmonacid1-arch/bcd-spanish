#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""BCD's OpenGL is a game's choice, and everything behind it waits for the key (OpenGL, build 632; docs/OPENGL.md).

A game's file (or bcd.cfg) says `gl-backend = zink` or `gl-backend = gles`; the app then exports MADEIRA_GL_BACKEND for that session
(WineProcessBridge.m: bcd_gl_session_setup) and everything OpenGL in the engine reads that one variable. Without the key a session must be
what it was before OpenGL existed: the GL-absent stub table bound to opengl32 (ntdll), no x18 store patching, nothing exported, nothing
logged. The ntdll functions (virtual_ios.c) and bcd_gl_session_setup are compiled and run on the host.
"""
import os
import random
import shutil
import subprocess
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pe_synth import build_pe

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[-1800:]) if detail and not cond else ""))
    ok = ok and bool(cond)


def function(src, head):
    i = src.index(head)
    j = src.index("\n}\n", i)
    return src[i:j + 3]


vi = (R / "build/ntdll-unix/virtual_ios.c").read_text()
bridge = (R / "app/Madeira/WineProcessBridge.m").read_text()


# ---- 2. ntdll --------------------------------------------------------------------------------------------------------------------------
roles_src = vi[vi.index("#define X18_ROLE_NONE 0"):vi.index("/* madeira-bcd: the destination of an ADD/SUB (immediate or register) that reads")]
sources = {
    "pe_name": function(vi, "const char *ios_pe_module_name( const void *image_base, size_t image_size )\n{"),
    "session_on": function(vi, "int ios_gl_session_on( void )"),
    "patch_stores": function(vi, "int ios_x18_patch_stores( const void *image, size_t image_size )"),
    "data_map": function(vi, "static unsigned char *ios_x18_build_data_map( const char *text, size_t text_size )"),
    "tramp_need": function(vi, "size_t ios_jit_x18_tramp_need( const char *text, size_t text_size, int stores )"),
    "real_unixlib": function(vi, "static int ios_gl_real_unixlib( void *module, BOOL wow )"),
}

if shutil.which("cc"):
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        prog = t / "x18.c"
        prog.write_text(f'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef int BOOL;
{roles_src}
{sources["pe_name"]}
{sources["session_on"]}
{sources["patch_stores"]}
#define IOS_X18_DATA_WORD(dm, off)     ((dm)[(((size_t)(off)) / 4) >> 3] & (1 << ((((size_t)(off)) / 4) & 7)))
{sources["data_map"]}
{sources["tramp_need"]}
{sources["real_unixlib"]}

int main( int argc, char **argv )
{{
    if (!strcmp( argv[1], "roles" ))
    {{
        unsigned int insn;
        int stores;
        while (scanf( "%x %d", &insn, &stores ) == 2)
            printf( "%d %d\\n", ios_insn_x18_role( insn ), ios_insn_x18_role_ex( insn, stores ) );
    }}
    else if (!strcmp( argv[1], "image" ))
    {{
        FILE *f = fopen( argv[2], "rb" );
        static unsigned char buf[1 << 16];
        size_t n = fread( buf, 1, sizeof(buf), f );
        fclose( f );
        printf( "%d %d %d\\n", ios_x18_patch_stores( buf, n ), ios_gl_real_unixlib( buf, 0 ), ios_gl_real_unixlib( buf, 1 ) );
    }}
    else if (!strcmp( argv[1], "need" ))
    {{
        FILE *f = fopen( argv[2], "rb" );
        static unsigned char buf[1 << 16];
        size_t n = fread( buf, 1, sizeof(buf), f );
        fclose( f );
        printf( "%zu %zu\\n", ios_jit_x18_tramp_need( (const char *)buf, n, 0 ), ios_jit_x18_tramp_need( (const char *)buf, n, 1 ) );
    }}
    return 0;
}}
''')
        exe = t / "x18"
        cc = subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function", "-Wno-sign-compare", "-Wno-unused-parameter",
                             "-Wno-tautological-compare", "-o", str(exe), str(prog)], capture_output=True, text=True)
        check("the extracted ntdll functions compile on the host without warnings", cc.returncode == 0 and not cc.stderr.strip(), cc.stderr)
        if cc.returncode == 0:
            # -- role forms
            def enc_str(rt, rn, imm12=1):   return 0xF9000000 | (imm12 << 10) | (rn << 5) | rt
            def enc_stur(rt, rn, simm9=-8): return 0xF8000000 | ((simm9 & 0x1FF) << 12) | (rn << 5) | rt
            def enc_stp(rt, rt2, rn, imm7=2): return 0xA9000000 | ((imm7 & 0x7F) << 15) | (rt2 << 10) | (rn << 5) | rt
            vectors = []
            store_cases = {
                "str x18, [sp, #8]": (enc_str(18, 31), True), "str x18, [x0]": (enc_str(18, 0, 0), True), "stur x18, [x0, #-8]": (enc_stur(18, 0), True),
                "stp x18, x1, [sp, #16]": (enc_stp(18, 1, 31), True), "stp x18, x0, [x2]": (enc_stp(18, 0, 2, 0), True),
                "str x0, [sp, #8]": (enc_str(0, 31), False), "str w18, [sp]": (0xB90003F2, False), "ldr x18, [x0]": (0xF9400012, False),
                "stp x18, x18, [sp]": (enc_stp(18, 18, 31), False), "str x18, [x18, #8]": (enc_str(18, 18), False),
            }
            for what, (e, _) in store_cases.items():
                vectors += [(e, 0), (e, 1)]
            rnd = random.Random(632)
            for _ in range(300000):
                e = rnd.getrandbits(32)
                # a third of them with x18 in a field the classifier looks at
                if rnd.random() < 0.33:
                    f = rnd.choice([0, 5, 10, 16])
                    e = (e & ~(0x1F << f)) | (18 << f)
                vectors += [(e, 0), (e, 1)]
            for _ in range(60000):   # the store forms with random registers and offsets, x18 as the value more often than chance gives
                form = rnd.choice(("str", "stur", "stp"))
                rt = 18 if rnd.random() < 0.7 else rnd.randrange(32)
                rn = rnd.randrange(32) if rnd.random() < 0.9 else 18
                rt2 = rnd.randrange(32) if rnd.random() < 0.9 else 18
                e = (enc_str(rt, rn, rnd.randrange(4096)) if form == "str" else enc_stur(rt, rn, rnd.randrange(-256, 256)) if form == "stur"
                     else enc_stp(rt, rt2, rn, rnd.randrange(-64, 64)))
                vectors += [(e, 0), (e, 1)]
            inp = "\n".join("%08x %d" % v for v in vectors) + "\n"
            out = subprocess.run([str(exe), "roles"], input=inp, capture_output=True, text=True).stdout.split("\n")[:-1]
            bad0, bad1 = [], []
            seen_rt = 0
            for (e, stores), line in zip(vectors, out):
                old, ex = map(int, line.split())
                if stores == 0 and ex != old:
                    bad0.append((hex(e), old, ex))
                if stores == 1:
                    rt, rn, rt2 = e & 0x1F, (e >> 5) & 0x1F, (e >> 10) & 0x1F
                    want = old
                    if old == 0 and rt == 18 and rn != 18 and (((e & 0xFFC00000) == 0xF9000000) or ((e & 0xFFE00C00) == 0xF8000000)
                                                              or ((e & 0xFFC00000) == 0xA9000000 and rt2 != 18)):
                        want = 4
                        seen_rt += 1
                    if ex != want:
                        bad1.append((hex(e), old, ex, want))
            check("stores = 0: ios_insn_x18_role_ex answers exactly ios_insn_x18_role on 700,000+ instructions (nothing else changes)", not bad0 and len(out) == len(vectors), bad0[:3])
            check("stores = 1: the store forms of x18 (STR, STUR, STP; value position) are role 4, every other answer is the old one", not bad1 and seen_rt > 5000, (bad1[:3], seen_rt))
            outs = {}
            for i, (what, (e, expect)) in enumerate(store_cases.items()):
                outs[what] = (int(out[2 * i].split()[1]), int(out[2 * i + 1].split()[1]))
            check("the crafted forms: each store of x18 is a patch site only with stores = 1; loads into x18, 32-bit stores, x18 as base are unchanged",
                  all((outs[w] == (0, 4) if want else outs[w][0] == outs[w][1]) for w, (_, want) in store_cases.items()), outs)

            # -- images
            def run_image(name, data, key):
                p = t / name
                p.write_bytes(data)
                env = {"PATH": os.environ.get("PATH", "")}
                if key:
                    env["MADEIRA_GL_BACKEND"] = key
                r = subprocess.run([str(exe), "image", str(p)], capture_output=True, text=True, env=env)
                return tuple(map(int, r.stdout.split())) if r.stdout.strip() else r.stderr
            shipped = build_pe(dll_name="opengl32.dll", exports=["wglCreateContext", "glClear"], image_base=0x7A800000, mapped=True)
            optin = build_pe(dll_name="opengl32.dll", exports=["wglCreateContext", "glClear"], image_base=0x180000000, mapped=True)
            other = build_pe(dll_name="gdi32.dll", exports=["CreateDCW"], image_base=0x180000000, mapped=True)
            upper = build_pe(dll_name="OPENGL32.DLL", exports=["glClear"], image_base=0x180000000, mapped=True)
            pe32 = build_pe(dll_name="opengl32.dll", exports=["glClear"], image_base=0x7A800000, pe32=True, machine=0x14C, mapped=True)
            # columns: patch_stores, real unixlib (64-bit caller), real unixlib (32-bit caller)
            cases = [
                ("no key, the shipped opengl32.dll (base 0x7a800000)", shipped, None, (0, 0, 0)),
                ("no key, the opt-in opengl32.dll", optin, None, (0, 0, 0)),
                ("an empty key counts as none", optin, "", (0, 0, 0)),
                ("key zink, the shipped opengl32.dll: x18 stores patched, but the 64-bit caller keeps the stub table", shipped, "zink", (1, 0, 1)),
                ("key zink, the opt-in opengl32.dll: stores patched, the real tables", optin, "zink", (1, 1, 1)),
                ("key gles, the opt-in opengl32.dll: the same", optin, "gles", (1, 1, 1)),
                ("key zink, another DLL: no store patching, a 64-bit caller keeps the stub table", other, "zink", (0, 1, 1)),
                ("key zink, the name in capitals (strcasecmp)", upper, "zink", (1, 1, 1)),
                ("key zink, a PE32 image: never the real table for a 64-bit caller", pe32, "zink", (0, 0, 1)),
                ("key zink, not a PE at all", b"this is not a program" * 20, "zink", (0, 0, 1)),
            ]
            for what, data, key, want in cases:
                got = run_image("img.bin", data, key)
                check(what + ": (patch stores, real table 64-bit, real table 32-bit) = %s" % (want,), got == want, got)

            # -- trampoline budget
            text = b"".join(struct.pack("<I", w) for w in (enc_str(18, 31), enc_stp(18, 1, 31), 0xD503201F, enc_stur(18, 0), 0xF9400012, enc_str(0, 18, 3)))
            p = t / "text.bin"
            p.write_bytes(text)
            r = subprocess.run([str(exe), "need", str(p)], capture_output=True, text=True).stdout.split()
            check("the trampoline budget counts the store sites only with stores = 1 (3 more sites of 40 bytes: the two-try form of round 677), "
                  "the old sites always (32 bytes)",
                  r == [str(32 * 1 + 0x1000), str(32 * 1 + 40 * 3 + 0x1000)], r)
else:
    print("SKIP: no cc here; the ntdll pieces were not compiled")

# ---- 3. the session ---------------------------------------------------------------------------------------------------------------------
fn = function(bridge, "static void bcd_gl_session_setup(NSString *bundlePath)")

if sys.platform == "darwin" and shutil.which("clang"):
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        prog = t / "setup.m"
        prog.write_text(f'''
#import <Foundation/Foundation.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "madeira_cfg.h"
{fn[:fn.index("static void bcd_gl_session_setup")].split("static int g_gl_love_hint_set;")[0] if False else "static int g_gl_love_hint_set;"}
{fn}
int main( int argc, char **argv )
{{
    @autoreleasepool {{ bcd_gl_session_setup( [NSString stringWithUTF8String:argv[1]] ); }}
    const char *b = getenv("MADEIRA_GL_BACKEND"), *d = getenv("MADEIRA_GL_DIR"), *l = getenv("LOVE_GRAPHICS_USE_OPENGLES");
    printf( "BACKEND=%s DIR=%s LOVE=%s HINT=%d\\n", b ? b : "-", d ? d : "-", l ? l : "-", g_gl_love_hint_set );
    return 0;
}}
''')
        exe = t / "setup"
        cc = subprocess.run(["clang", "-fobjc-arc", "-Wall", "-Wno-unused-function", "-I", str(R / "build"), "-framework", "Foundation", "-o", str(exe), str(prog)],
                            capture_output=True, text=True)
        check("bcd_gl_session_setup compiles on the host (Foundation, madeira_cfg.h)", cc.returncode == 0, cc.stderr[-1500:])
        if cc.returncode == 0:
            docs = t / "Documents"
            docs.mkdir()
            gamecfg = t / "game.cfg"
            bundle_zink = t / "with-zink.app"
            (bundle_zink / "gl").mkdir(parents=True)
            (bundle_zink / "gl/libOSMesa.dylib").write_bytes(b"x")
            (bundle_zink / "gl/libMoltenVK.dylib").write_bytes(b"x")
            bundle_none = t / "without.app"
            bundle_none.mkdir()

            def run(bcd=None, game=None, env=None, bundle=bundle_zink):
                (docs / "bcd.cfg").unlink(missing_ok=True)
                gamecfg.unlink(missing_ok=True)
                if bcd is not None:
                    (docs / "bcd.cfg").write_text(bcd)
                e = {"PATH": os.environ.get("PATH", ""), "MADEIRA_DOCS_DIR": str(docs)}
                if game is not None:
                    gamecfg.write_text(game)
                    e["MADEIRA_CFG_GAME"] = str(gamecfg)
                e.update(env or {})
                r = subprocess.run([str(exe), str(bundle)], capture_output=True, text=True, env=e)
                return r.stdout.strip(), r.stderr.strip()
            out, err = run()
            check("no key anywhere: nothing exported, nothing logged", out == "BACKEND=- DIR=- LOVE=- HINT=0" and err == "", (out, err))
            out, err = run(bcd="# nothing about GL\nswap-mb = 2048\n", game="fence-chain = 6\n")
            check("other keys only: the same", out == "BACKEND=- DIR=- LOVE=- HINT=0" and err == "", (out, err))
            out, err = run(game="gl-backend = zink\n")
            check("the game's gl-backend = zink exports the backend and the bundle's gl folder, and logs once",
                  out == f"BACKEND=zink DIR={bundle_zink}/gl LOVE=- HINT=0" and err.count("\n") == 0 and "gl-backend=zink: OpenGL is on for this session" in err
                  and "Zink and MoltenVK bundled: yes" in err, (out, err))
            out, err = run(bcd="gl-backend = zink\n", game="gl-backend = gles\n")
            check("the game's own file wins over bcd.cfg; gles sets LOVE's OpenGL ES hint", out == f"BACKEND=gles DIR={bundle_zink}/gl LOVE=1 HINT=1" and "OpenGL ES" in err, (out, err))
            out, err = run(game="gl-backend = ZINK\n")
            check("the word is read in any case", out.startswith("BACKEND=zink "), (out, err))
            out, err = run(game="gl-backend = gles\n", env={"LOVE_GRAPHICS_USE_OPENGLES": "0"})
            check("a LOVE hint the game's file set is never replaced (and is not ours to drop)", out == f"BACKEND=gles DIR={bundle_zink}/gl LOVE=0 HINT=0", (out, err))
            out, err = run(game="gl-backend = zink\n", bundle=bundle_none)
            check("a bundle without the gl folder still turns the driver on (it falls back to OpenGL ES by itself) and says so",
                  out.startswith("BACKEND=zink ") and "Zink and MoltenVK bundled: no" in err and "falls back to OpenGL ES" in err, (out, err))
            for word in ("on", "1", "true", "opengl", "vulkan"):
                out, err = run(game=f"gl-backend = {word}\n")
                check(f"gl-backend = {word} is not a word the engine knows: nothing exported, and the log says so",
                      out == "BACKEND=- DIR=- LOVE=- HINT=0" and f"gl-backend={word} is not zink or gles: OpenGL stays off" in err, (out, err))
            out, err = run(game="gl-backend =\n")
            check("an empty value removes the choice: nothing exported, nothing logged", out == "BACKEND=- DIR=- LOVE=- HINT=0" and err == "", (out, err))
            out, err = run(env={"MADEIRA_GL_BACKEND": "zink"})
            check("an env.MADEIRA_GL_BACKEND line (already exported) works like the key", out.startswith("BACKEND=zink DIR="), (out, err))
            out, err = run(env={"MADEIRA_GL_BACKEND": "nonsense", "MADEIRA_GL_DIR": "/x"})
            check("... a stray value is dropped, with its folder", out == "BACKEND=- DIR=- LOVE=- HINT=0", (out, err))
else:
    print("SKIP: no macOS clang; the session setup was not compiled")

print("PASS: OpenGL key" if ok else "FAIL: OpenGL key")
sys.exit(0 if ok else 1)
