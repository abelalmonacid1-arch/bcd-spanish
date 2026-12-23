#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Vulkan for 32-bit programs (build 660): the same `vulkan = moltenvk` key, for an i386 game.

Part A needs only this repository:
  - the session code itself, compiled from WineProcessBridge.m and run against temporary folders: with the key off nothing is
    linked anywhere and MADEIRA_VULKAN_LIBRARY is not set, a link an earlier session made is removed, the user's own file is not
    touched; with the key on syswow64 gets exactly the two links, or a log line when the build has no i386 set.

Part B needs the wine submodule (WINE_SRC, default <repository>/wine) and, for the harness, the generated Wine headers of a
configured tree (WINE_GEN_INCLUDE, default <wine>/build-macos/include, which the build has by then):
  - vulkan_thunks.c converts guest addresses through the ios_wow helpers; what is left of UlongToPtr / PtrToUlong in the thunks
    is only window, module and kernel handles and callback addresses; the `#ifdef _WIN64` blocks (the code of 64-bit callers) use
    none of the conversions;
  - the generator: where a Vulkan registry is at hand (BCD_VK_XML / BCD_VK_VIDEO_XML, or toolchains/MoltenVK's Vulkan-Headers),
    make_vulkan writes thunks that follow the same rules;
  - when an unstripped i386 winevulkan.dll is at hand (BCD_VK32_I386_DLL, or wine/build-i386) with llvm-dwarfdump: the argument
    blocks of the real 32-bit DLL (its debug info) against the layouts the unix thunks read, block by block;
  - the harness (tests/host/vulkan-wow64): winevulkan's unix side and win32u's Vulkan layer as BCD builds them, driven as a
    32-bit program in a guest window 4 GB-aligned above 4 GB, against a stand-in Vulkan library with MoltenVK's memory model, then
    with VK_EXT_map_memory_placed, then with neither (the refusal); and a 64-bit program in the same session, for which nothing
    may change.

    python3 tests/host/check-vulkan-wow64.py [--require-wine] [-v]
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
here = root / "tests/host/vulkan-wow64"
ok = True
REQUIRE = "--require-wine" in sys.argv
VERBOSE = "-v" in sys.argv


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:3000])
    sys.stdout.flush()


def function(source, start):
    a = source.index(start)
    b = source.index("{", a)
    depth, c = 1, b + 1
    while depth:
        depth += (source[c] == "{") - (source[c] == "}")
        c += 1
    return source[a:c]


# ============================================================================================================== Part A: this repository

bridge = (root / "app/Madeira/WineProcessBridge.m").read_text()
links = function(bridge, "static void bcd_vulkan32_session_links(")
setup = function(bridge, "static void bcd_vulkan_session_setup(")

# ---- the session code, run
if shutil.which("clang") and sys.platform == "darwin":
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "session.m").write_text('''
#import <Foundation/Foundation.h>
#include <sys/stat.h>
#include <unistd.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
static int madeira_cfg_get(const char *key, char *buf, size_t size)
{
    const char *v = getenv("TEST_CFG_VULKAN");
    if (strcmp(key, "vulkan") || !v) return 0;
    snprintf(buf, size, "%s", v);
    return 1;
}
/* KosmicKrisp's two pieces of the bridge that the setup uses (the device question needs Metal 4; the test answers it) */
static const char *bcd_kosmickrisp_unusable(void) { return getenv("TEST_KK_UNUSABLE"); }
static int g_kk_cache_dir_set, g_kk_cache_size_set;
''' + links + "\n" + setup + '''
int main(int argc, char **argv)
{
    @autoreleasepool {
        bcd_vulkan_session_setup([NSFileManager defaultManager], @(argv[1]), @(argv[2]), argc > 3 && argv[3][0] == '1');
        const char *lib = getenv("MADEIRA_VULKAN_LIBRARY");
        printf("LIB=%s\\n", lib ? lib : "(unset)");
    }
    return 0;
}
''')
        r = subprocess.run(["clang", "-fobjc-arc", "-framework", "Foundation", "-Wno-unused-function", str(tmp / "session.m"), "-o", str(tmp / "session")],
                           capture_output=True, text=True)
        check("the session code of WineProcessBridge.m compiles on its own for the host", r.returncode == 0, r.stderr)
        if r.returncode == 0:
            def world(name, i386_set=True, bundle32=True, bundle64=True, kosmickrisp=False):
                w = tmp / name
                for d in ("system32", "sysx64") + (("syswow64",) if i386_set else ()):
                    (w / "prefix/drive_c/windows" / d).mkdir(parents=True)
                (w / "bundle/gl").mkdir(parents=True)
                (w / "bundle/gl/libMoltenVK.dylib").write_text("x")
                if kosmickrisp:
                    (w / "bundle/gl/libvulkan_kosmickrisp.dylib").write_text("x")
                for arch, want in (("arm64ec-windows", bundle64), ("i386-windows", bundle32)):
                    if want:
                        (w / "bundle/vulkan" / arch).mkdir(parents=True)
                        for f in ("winevulkan.dll", "vulkan-1.dll"):
                            (w / "bundle/vulkan" / arch / f).write_text(arch)
                return w

            def run(w, key, ec="0", kk_unusable=None):
                env = dict(os.environ)
                for name in ("MADEIRA_VULKAN_LIBRARY", "TEST_CFG_VULKAN", "TEST_KK_UNUSABLE", "MADEIRA_GL_BACKEND"):
                    env.pop(name, None)
                # the KosmicKrisp branch leaves an existing shader cache folder alone: the test's run creates nothing in Library/Caches
                env["MESA_SHADER_CACHE_DIR"] = str(tmp / "shader-cache-of-the-test")
                if key is not None:
                    env["TEST_CFG_VULKAN"] = key
                if kk_unusable:
                    env["TEST_KK_UNUSABLE"] = kk_unusable
                r = subprocess.run([str(tmp / "session"), str(w / "prefix"), str(w / "bundle"), ec], capture_output=True, text=True, env=env)
                return r.stdout + r.stderr

            def listing(w):
                out = {}
                for d in ("system32", "sysx64", "syswow64"):
                    p = w / "prefix/drive_c/windows" / d
                    if p.is_dir():
                        for f in sorted(p.iterdir()):
                            out[f"{d}/{f.name}"] = os.readlink(f) if f.is_symlink() else "FILE"
                return out

            for key in (None, "", "off", "0", "dxvk"):
                w = world("off-%s" % (key if key else repr(key).strip("'")))
                log = run(w, key)
                check(f"key {key!r}: nothing is linked in system32, sysx64 or syswow64, and MADEIRA_VULKAN_LIBRARY stays unset",
                      listing(w) == {} and "LIB=(unset)" in log and "32-bit" not in log, (listing(w), log))
            w = world("on")
            log = run(w, "moltenvk")
            got = listing(w)
            check("key moltenvk: syswow64 gets exactly the two links, into the bundle's vulkan/i386-windows, and the log says so",
                  {k: v for k, v in got.items() if k.startswith("syswow64/")} ==
                  {"syswow64/" + f: str(w / "bundle/vulkan/i386-windows" / f) for f in ("winevulkan.dll", "vulkan-1.dll")}
                  and "Vulkan for 32-bit programs is on for this session (2 Vulkan DLL links in syswow64" in log
                  and "LIB=" + str(w / "bundle/gl/libMoltenVK.dylib") in log, (got, log))
            log = run(w, None)
            check("...and the next session without the key takes them away again (and the 64-bit ones, as before)",
                  listing(w) == {} and "LIB=(unset)" in log, (listing(w), log))
            (w / "prefix/drive_c/windows/syswow64/vulkan-1.dll").write_text("the user's own")
            log = run(w, "moltenvk")
            got = listing(w)
            check("a real file named vulkan-1.dll in syswow64 (the user's) is left alone, with the key on and off",
                  got.get("syswow64/vulkan-1.dll") == "FILE" and "syswow64\\vulkan-1.dll is a file, not a link: left as it is" in log
                  and (run(w, None), listing(w).get("syswow64/vulkan-1.dll"))[1] == "FILE", (got, log))
            w = world("no-bundle32", bundle32=False)
            log = run(w, "moltenvk")
            check("a build without the i386 pair: 64-bit Vulkan is on, no 32-bit link is made, and the log says which file is missing",
                  not any(k.startswith("syswow64/") for k in listing(w)) and "no Vulkan for 32-bit programs in this build" in log
                  and "vulkan/i386-windows/winevulkan.dll is missing" in log and "Vulkan is on for this session" in log, (listing(w), log))
            w = world("no-i386-set", i386_set=False)
            log = run(w, "moltenvk")
            check("a build without the 32-bit set at all: no syswow64 folder is made, no 32-bit line is logged",
                  not (w / "prefix/drive_c/windows/syswow64").exists() and "32-bit" not in log, log)
            w = world("no-bundle64", bundle64=False)
            log = run(w, "moltenvk")
            check("the 64-bit pair missing: Vulkan stays off as a whole, 32-bit included",
                  listing(w) == {} and "Vulkan stays off" in log and "LIB=(unset)" in log, (listing(w), log))
            # the key's other word (KosmicKrisp, build 660): the same links; which memory route is used is win32u's choice by the library's extensions
            w = world("kosmickrisp", kosmickrisp=True)
            log = run(w, "kosmickrisp")
            got = listing(w)
            check("key kosmickrisp on a device that can run it: the 32-bit program gets the same two links, and the log names the word",
                  {k: v for k, v in got.items() if k.startswith("syswow64/")} ==
                  {"syswow64/" + f: str(w / "bundle/vulkan/i386-windows" / f) for f in ("winevulkan.dll", "vulkan-1.dll")}
                  and "vulkan=kosmickrisp: Vulkan for 32-bit programs is on for this session (2 Vulkan DLL links in syswow64" in log
                  and "LIB=" + str(w / "bundle/gl/libvulkan_kosmickrisp.dylib") in log
                  and not (tmp / "shader-cache-of-the-test").exists(), (got, log))
            log = run(w, "kosmickrisp", kk_unusable="KosmicKrisp needs iOS 26 or later")
            check("...on a device that cannot: Vulkan stays off, and the links of the session before are gone, 32-bit ones too",
                  listing(w) == {} and "vulkan=kosmickrisp: Vulkan stays off, KosmicKrisp needs iOS 26 or later" in log
                  and "LIB=(unset)" in log and "32-bit" not in log, (listing(w), log))
            w = world("kosmickrisp-not-bundled")
            run(w, "moltenvk")
            log = run(w, "kosmickrisp")
            check("...in a build without the library: Vulkan stays off, nothing is linked (MoltenVK is not taken instead)",
                  listing(w) == {} and "Vulkan stays off" in log and "LIB=(unset)" in log and "32-bit" not in log, (listing(w), log))
else:
    print("skip the session code run (needs clang on macOS)")

# ---- the package check, run against made-up packages
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / "tools").mkdir()
    shutil.copy(root / "tools/check-vulkan-shipped.py", tmp / "tools/check-vulkan-shipped.py")
    app = tmp / "app/Madeira"

    def pe(path, machine_word, size):
        path.parent.mkdir(parents=True, exist_ok=True)
        data = bytearray(size)
        data[0:2] = b"MZ"
        data[0x3C:0x40] = (0x80).to_bytes(4, "little")
        data[0x80:0x84] = b"PE\0\0"
        data[0x84:0x86] = machine_word.to_bytes(2, "little")
        path.write_bytes(data)

    def shipped():
        r = subprocess.run([sys.executable, str(tmp / "tools/check-vulkan-shipped.py")], capture_output=True, text=True)
        return [l for l in r.stdout.splitlines() if "i386" in l]

    no_farm = shipped()
    pe(app / "i386-windows/ntdll.dll", 0x14c, 4096)
    missing = shipped()
    pe(app / "vulkan/i386-windows/winevulkan.dll", 0x14c, 380_928)
    pe(app / "vulkan/i386-windows/vulkan-1.dll", 0x14c, 49_152)
    present = shipped()
    pe(app / "vulkan/i386-windows/winevulkan.dll", 0x8664, 380_928)
    wrong = shipped()
    pe(app / "vulkan/i386-windows/winevulkan.dll", 0x14c, 380_928)
    pe(app / "i386-windows/vulkan-1.dll", 0x14c, 49_152)
    in_farm = shipped()
    check("the package check: no word about i386 without the 32-bit farm; with it, a missing pair, a wrong machine and a Vulkan DLL inside the farm are each refused",
          no_farm == [] and present == [] and len(missing) == 2 and all("is missing" in l for l in missing)
          and len(wrong) == 1 and "machine 0x8664, want an i386 image" in wrong[0]
          and len(in_farm) == 1 and "is in the 32-bit farm" in in_farm[0], (no_farm, missing, present, wrong, in_farm))

# ============================================================================================================ Part B: the wine tree
wine = Path(os.environ.get("WINE_SRC", root / "wine"))
RELS = ["dlls/winevulkan/make_vulkan", "dlls/winevulkan/vulkan_thunks.c", "dlls/winevulkan/vulkan_private.h",
        "dlls/winevulkan/vulkan.c", "dlls/win32u/vulkan.c"]
have_wine = all((wine / rel).is_file() for rel in RELS)
if not have_wine:
    if REQUIRE:
        check("the wine tree is there (--require-wine)", False, f"{wine} has no dlls/winevulkan: set WINE_SRC")
    else:
        print(f"skip the Wine files, the generator and the harness: no wine tree at {wine} (set WINE_SRC)")
    print("PASS" if ok else "FAILED")
    sys.exit(0 if ok else 1)


src = {rel: (wine / rel).read_text() for rel in RELS}
with tempfile.TemporaryDirectory() as tmp_name:
    tmp = Path(tmp_name)

    # ---- Wine's files
    thunks = src["dlls/winevulkan/vulkan_thunks.c"]
    win64 = lambda text: re.findall(r"#ifdef _WIN64\n.*?\n#endif[^\n]*\n", text, re.S)

    def thunk_checks(text, what, host_min):
        check(f"{what}: the thunks convert guest addresses through ios_wow_host_ptr / ios_wow_guest_ptr32",
              text.count("ios_wow_host_ptr(") > host_min and "ios_wow_guest_ptr32(" in text, text.count("ios_wow_host_ptr("))
        kept = [l.strip() for l in text.split("\n") if "UlongToPtr(" in l or "PtrToUlong(" in l]
        check(f"{what}: what is left of UlongToPtr / PtrToUlong in the thunks is only window, module and kernel handles and callback addresses",
              kept and all(re.search(r"\((HWND|HINSTANCE|HANDLE|PFN_\w+)\)UlongToPtr\(", l) or re.match(r"pHandle_host = UlongToPtr\(\*", l)
                           or re.search(r"= PtrToUlong\(pHandle_host\);$", l) for l in kept), kept[:20])
        blocks = win64(text)
        check(f"{what}: the code of 64-bit callers uses none of the conversions: every `#ifdef _WIN64` block (the thunk64 functions, the win64 conversions, the 64-bit table)",
              len(blocks) >= 700
              and sum("thunk64_" in b.split("\n")[1] for b in blocks) > 600 and any("__wine_unix_call_funcs[]" in b for b in blocks)
              and "ios_wow_" not in "".join(blocks), len(blocks))

    thunk_checks(thunks, "vulkan_thunks.c", 3000)
    w32src = src["dlls/win32u/vulkan.c"]

    # ---- the generator
    reg = None
    for cand in (os.environ.get("BCD_VK_XML"), root / "toolchains/MoltenVK/External/Vulkan-Headers/registry/vk.xml"):
        if cand and Path(cand).is_file():
            reg = Path(cand)
            break
    video = Path(os.environ.get("BCD_VK_VIDEO_XML", reg.parent / "video.xml")) if reg else None
    if reg and video and video.is_file():
        g = tmp / "gen"
        (g / "dlls/winevulkan").mkdir(parents=True)
        (g / "dlls/vulkan-1").mkdir(parents=True)
        (g / "include/wine").mkdir(parents=True)
        (g / "dlls/winevulkan/make_vulkan").write_text(src["dlls/winevulkan/make_vulkan"])
        shutil.copy(wine / "dlls/winevulkan/winevk.xml", g / "dlls/winevulkan/winevk.xml")
        r = subprocess.run([sys.executable, "make_vulkan", "-x", str(reg), "-X", str(video)], cwd=g / "dlls/winevulkan", capture_output=True, text=True)
        out = g / "dlls/winevulkan/vulkan_thunks.c"
        if r.returncode != 0:
            print(f"skip the generator check: make_vulkan cannot read the registry at {reg} ({r.stderr.strip().splitlines()[-1:]})")
        else:
            check(f"make_vulkan writes vulkan_thunks.c from the registry at hand ({reg.parent.parent.name})", out.is_file(), r.stderr[-800:])
            if out.is_file():
                thunk_checks(out.read_text(), "make_vulkan's output", 2000)
    else:
        print("skip the generator check: no Vulkan registry at hand (BCD_VK_XML, or toolchains/MoltenVK/External/Vulkan-Headers/registry/vk.xml)")

    # ---- the harness
    geninc = Path(os.environ.get("WINE_GEN_INCLUDE", wine / "build-macos/include"))
    if not (geninc / "objidlbase.h").is_file() or not shutil.which("cc"):
        if REQUIRE:
            check("the generated Wine headers are there for the harness (--require-wine)", False,
                  f"{geninc} has no objidlbase.h: set WINE_GEN_INCLUDE to a configured tree's include folder (after `make include`)")
        else:
            print(f"skip the harness: no generated Wine headers at {geninc} (set WINE_GEN_INCLUDE)")
    else:
        def build(name):
            w = tmp / name
            wv = w / "wv"
            t = w / "t"
            inc = w / "inc"
            for p in (wv, t / "build/win32u-unix", t / "wine/dlls/win32u", inc):
                p.mkdir(parents=True)
            (inc / "config.h").write_text("/* the harness's config.h: nothing of the host's configuration matters to these files */\n#define HAVE_CLOCK_GETTIME 1\n")
            for f in ("vulkan.c", "vulkan_thunks.c", "vulkan_private.h"):
                (wv / f).write_text(src["dlls/winevulkan/" + f])
            (t / "wine/dlls/win32u/vulkan.c").write_text(w32src)
            for f in ("vulkan_ios.c", "vulkan_surface_ios.c", "config_ios.h"):
                shutil.copy(root / "build/win32u-unix" / f, t / "build/win32u-unix" / f)
            thunk_src = (wv / "vulkan_thunks.c").read_text()
            blocks = re.findall(r"static (?:NTSTATUS|void) thunk32_(\w+)\(void \*args\)\n\{\n    struct\n    \{\n(.*?)    \} \*params = args;", thunk_src, re.S)
            layout = "".join('    printf( "%s %u", "{0}", (unsigned)sizeof(struct p32_{0}) );\n'.format(n)
                             + "".join('    printf( " %s@%u", "{1}", (unsigned)offsetof(struct p32_{0}, {1}) );\n'.format(n, f)
                                       for f in re.findall(r"(\w+);\n", body))
                             + '    printf( "\\n" );\n' for n, body in blocks)
            (wv / "params32.h").write_text("/* each wow64 thunk's own argument block, cut out of vulkan_thunks.c */\n"
                                           + "".join(f"struct p32_{n}\n{{\n{body}}};\n\n" for n, body in blocks)
                                           + "struct p32_is_available\n{\n    UINT32 handle;\n    UINT32 name;\n};\n\n"
                                           + "/* --layout: the size of every block and the offset of every field, as this (64-bit) compiler lays them out */\n"
                                           + "static void dump_layout(void)\n{\n" + layout + "}\n")
            common = ["cc", "-O0", "-g", "-fno-strict-aliasing", "-Wno-implicit-function-declaration", "-Wno-int-conversion", "-Wno-pragma-pack",
                      "-Wno-unused-value", "-D__WINESRC__", "-D_ACRTIMP=", "-DWINBASEAPI=", "-DWINE_UNIX_LIB", "-DWINE_IOS=1"]
            wv_flags = ["-include", str(inc / "config.h"), "-D_NTSYSTEM_", f"-I{inc}", f"-I{wv}", f"-I{here}", f"-I{wine / 'dlls/winevulkan'}", f"-I{wine / 'include'}"]
            w32_flags = ["-include", str(t / "build/win32u-unix/config_ios.h"), "-D_WIN32U_", '-DSYSTEMDLLPATH=""', f"-I{inc}", f"-I{here}",
                         f"-I{t / 'build/win32u-unix'}", f"-I{wine / 'dlls/win32u'}", f"-I{wine / 'include'}", f"-I{geninc}"]
            steps = [
                common + ["-dynamiclib", "-include", str(inc / "config.h"), f"-I{inc}", f"-I{here}", f"-I{wine / 'include'}", str(here / "mock_icd.c"), "-o", str(w / "libmockvk.dylib")],
                common + wv_flags + ["-c", str(wv / "vulkan.c"), "-o", str(w / "vulkan.o")],
                common + wv_flags + ["-c", str(here / "harness.c"), "-o", str(w / "harness.o")],
                common + w32_flags + ["-c", str(t / "build/win32u-unix/vulkan_ios.c"), "-o", str(w / "win32u.o")],
                common + w32_flags + ["-c", str(here / "win32u_stubs.c"), "-o", str(w / "stubs.o")],
                ["cc", str(w / "vulkan.o"), str(w / "harness.o"), str(w / "win32u.o"), str(w / "stubs.o"), "-o", str(w / "harness")],
            ]
            for cmd in steps:
                r = subprocess.run(cmd, capture_output=True, text=True)
                if r.returncode != 0:
                    # BCD 2026-12-16. The last clang line omits the unresolved symbol.
                    if "Undefined symbols" in r.stderr:
                        return w, r.stderr[-2400:]
                    errs = [l for l in r.stderr.splitlines() if "error" in l][:12]
                    return w, "\n".join(errs) or r.stderr[-1500:]
            return w, None

        def harness(w, mode):
            env = dict(os.environ, MADEIRA_VULKAN_LIBRARY=str(w / "libmockvk.dylib"), MOCKVK_MODE=mode)
            r = subprocess.run([str(w / "harness")] + (["-v"] if VERBOSE else []), capture_output=True, text=True, env=env)
            return r.returncode, r.stdout, r.stderr

        w, err = build("h")
        check("the harness builds: winevulkan's unix side and win32u's Vulkan layer as BCD builds them, for the host", err is None, err)
        if err is None:
            for mode, what in (("host", "MoltenVK's memory model (VK_EXT_external_memory_host)"),
                               ("placed", "a library with VK_EXT_map_memory_placed"),
                               ("none", "a library that can place no mapping (the refusal)")):
                code, out, errtext = harness(w, mode)
                lines = [l for l in out.splitlines() if l.startswith(("ok", "FAIL", "     "))]
                for l in lines:
                    print("     | " + l)
                if VERBOSE and errtext:
                    print(errtext)
                check(f"the harness passes with {what}", code == 0 and lines and lines[-1].startswith("ok  ") and not any(l.startswith("FAIL") for l in lines),
                      out[-2500:] + errtext[-1500:])
        # ---- the real i386 winevulkan.dll's argument blocks against the thunks' (when an unstripped one and llvm-dwarfdump are at hand)
        dll = Path(os.environ.get("BCD_VK32_I386_DLL", wine / "build-i386/dlls/winevulkan/i386-windows/winevulkan.dll"))
        dwarfdump = shutil.which("llvm-dwarfdump") or next((str(c) for c in (Path("/usr/local/opt/llvm/bin/llvm-dwarfdump"),
                                                                             Path("/opt/homebrew/opt/llvm/bin/llvm-dwarfdump")) if c.is_file()), None)
        if err is None and dll.is_file() and dwarfdump:
            r = subprocess.run([str(w / "harness"), "--layout"], capture_output=True, text=True)
            host = {}
            for line in r.stdout.splitlines():
                name, size, *fields = line.split()
                host[name] = (int(size), [(f.split("@")[0], int(f.split("@")[1])) for f in fields])
            d = subprocess.run([dwarfdump, "--debug-info", str(dll)], capture_output=True, text=True).stdout
            pe, cur, member = {}, None, None
            for line in d.splitlines():
                m = re.search(r"DW_TAG_(\w+)", line)
                if m:
                    if m.group(1) == "structure_type":
                        cur, member = {"name": None, "size": None, "fields": []}, None
                    elif m.group(1) == "member" and cur is not None:
                        member = [None, None]
                        cur["fields"].append(member)
                    else:
                        cur = member = None
                    continue
                if cur is None:
                    continue
                m = re.search(r'DW_AT_name\s+\("([^"]+)"\)', line)
                if m:
                    if member is not None:
                        member[0] = m.group(1)
                    else:
                        cur["name"] = m.group(1)
                        key = m.group(1)[:-len("_params")]
                        if m.group(1).endswith("_params") and not pe.get(key, {}).get("fields"):   # a bare declaration never replaces the definition
                            pe[key] = cur
                m = re.search(r"DW_AT_byte_size\s+\((0x[0-9a-f]+)\)", line)
                if m and member is None and cur["size"] is None:
                    cur["size"] = int(m.group(1), 16)
                m = re.search(r"DW_AT_data_member_location\s+\((0x[0-9a-f]+)\)", line)
                if m and member is not None:
                    member[1] = int(m.group(1), 16)
            both = sorted(set(host) & set(pe))
            bad = [n for n in both if host[n] != (pe[n]["size"], [tuple(f) for f in pe[n]["fields"]])]
            check(f"the i386 winevulkan.dll's argument blocks (its debug info) are laid out exactly as the unix thunks read them: {len(both)} of {len(host)} blocks compared",
                  len(both) >= 600 and not bad, [(n, host[n], pe[n]) for n in bad[:3]] or (len(host), len(pe)))
        else:
            print("skip the i386 block layout comparison: no unstripped i386 winevulkan.dll (BCD_VK32_I386_DLL, or wine/build-i386) or no llvm-dwarfdump")

print("PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
