#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The patched MoltenVK as a second, opt-in Vulkan library (round 669; bcd-games pull request #57 by RageMC).

`vulkan = moltenvk-patched` runs Wine's Vulkan on gl/libMoltenVK_patched.dylib (MoltenVK v1.4.2 plus later MoltenVK work, nivogli's Enshrouded changes and RageMC's
fixes, SPIRV-Cross plus one change), built from the pinned worktrees build/src/moltenvk and build/src/spirv-cross (build/pins.txt, tools/src.sh). Everything else stays what it was: `vulkan = moltenvk`, `vulkan = kosmickrisp` and Zink load the plain, unmodified
libMoltenVK.dylib, and no session loads two MoltenVKs. This file runs, on macOS with clang
and Xcode: the session code against temporary folders, Zink's choice of library, the packaging check against made-up packages, and the build script in a scratch
tree against stand-in sources (`make` and fetchDependencies are stand-ins, xcodebuild must not run).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:2500])
    sys.stdout.flush()


def function(source, start):
    a = source.index(start)
    b = source.index("{", a)
    depth, c = 1, b + 1
    while depth:
        depth += (source[c] == "{") - (source[c] == "}")
        c += 1
    return source[a:c]


# ===================================================================================================================== 1. the app's code
bridge = (R / "app/Madeira/WineProcessBridge.m").read_text()
setup = function(bridge, "static void bcd_vulkan_session_setup(")
gl = (R / "build/win32u-unix/opengl_ios.c").read_text()
zink = function(gl, "static BOOL zink_init(void)")
block = function(zink, "    {\n        const char *zink_vk = getenv( \"MADEIRA_ZINK_VULKAN\" ), *session_vk = getenv( \"MADEIRA_VULKAN_LIBRARY\" );")

# ===================================================================================================================== 2. runs on this Mac
mac = sys.platform == "darwin" and shutil.which("clang") and shutil.which("xcrun")
if not mac:
    print("skip the runs (they need macOS with clang and Xcode's tools)")
    sys.exit(0)

ios = subprocess.run(["xcrun", "-sdk", "iphoneos", "--show-sdk-path"], capture_output=True, text=True).returncode == 0

# ---- 2a. the session code, compiled from WineProcessBridge.m
with tempfile.TemporaryDirectory(prefix="bcd-mvkp-session-") as tmp:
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
static const char *bcd_kosmickrisp_unusable(void) { return getenv("TEST_KK_UNUSABLE"); }
static int g_kk_cache_dir_set, g_kk_cache_size_set;
''' + function(bridge, "static void bcd_vulkan32_session_links(") + "\n" + setup + '''
int main(int argc, char **argv)
{
    @autoreleasepool {
        bcd_vulkan_session_setup([NSFileManager defaultManager], @(argv[1]), @(argv[2]), 0);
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
        def world(name, plain_lib=True, patched=False, kk=False):
            w = tmp / name
            for d in ("system32", "sysx64", "syswow64"):
                (w / "prefix/drive_c/windows" / d).mkdir(parents=True)
            (w / "bundle/gl").mkdir(parents=True)
            for want, f in ((plain_lib, "libMoltenVK.dylib"), (patched, "libMoltenVK_patched.dylib"), (kk, "libvulkan_kosmickrisp.dylib")):
                if want:
                    (w / "bundle/gl" / f).write_text("x")
            for arch in ("arm64ec-windows", "i386-windows"):
                (w / "bundle/vulkan" / arch).mkdir(parents=True)
                for f in ("winevulkan.dll", "vulkan-1.dll"):
                    (w / "bundle/vulkan" / arch / f).write_text(arch)
            return w

        def run(w, key):
            env = dict(os.environ)
            for n in ("MADEIRA_VULKAN_LIBRARY", "TEST_CFG_VULKAN", "TEST_KK_UNUSABLE", "MADEIRA_GL_BACKEND"):
                env.pop(n, None)
            env["MESA_SHADER_CACHE_DIR"] = str(tmp / "shader-cache-of-the-test")
            if key is not None:
                env["TEST_CFG_VULKAN"] = key
            r = subprocess.run([str(tmp / "session"), str(w / "prefix"), str(w / "bundle")], capture_output=True, text=True, env=env)
            return r.stdout + r.stderr

        def links(w):
            out = {}
            for d in ("system32", "sysx64", "syswow64"):
                for f in sorted((w / "prefix/drive_c/windows" / d).iterdir()):
                    out[f"{d}/{f.name}"] = os.readlink(f) if f.is_symlink() else "FILE"
            return out

        w = world("both", patched=True)
        log = run(w, "moltenvk")
        check("key moltenvk with both libraries in the bundle: the plain library, as before",
              "LIB=" + str(w / "bundle/gl/libMoltenVK.dylib") in log and "vulkan=moltenvk: Vulkan is on for this session" in log and "patched" not in log.lower(), log)
        log = run(w, "moltenvk-patched")
        got = links(w)
        check("key moltenvk-patched: MADEIRA_VULKAN_LIBRARY is the patched library, system32, sysx64 and syswow64 get their links, the log says the word",
              "LIB=" + str(w / "bundle/gl/libMoltenVK_patched.dylib") in log and "vulkan=moltenvk-patched: Vulkan is on for this session (MADEIRA_VULKAN_LIBRARY=" in log
              and len(got) == 6 and all(v.startswith(str(w / "bundle/vulkan/")) for v in got.values())
              and "vulkan=moltenvk-patched: Vulkan for 32-bit programs is on for this session" in log, (got, log))
        check("...in any case", "LIB=" + str(w / "bundle/gl/libMoltenVK_patched.dylib") in run(w, "MoltenVK-Patched"))
        log = run(w, None)
        check("...and a session without the key takes the links away again and exports nothing", links(w) == {} and "LIB=(unset)" in log, (links(w), log))
        w = world("no-patched")
        log = run(w, "moltenvk-patched")
        check("a build without the patched library (the plain one is there): Vulkan stays off, nothing is linked, the library is not exported, the log says why and the other "
              "MoltenVK is not taken instead",
              links(w) == {} and "LIB=(unset)" in log and "vulkan=moltenvk-patched: Vulkan stays off, this build does not have the patched MoltenVK" in log
              and "libMoltenVK.dylib" not in log and "32-bit" not in log, (links(w), log))
        run(w, "moltenvk")
        log = run(w, "moltenvk-patched")
        check("...also when the session before had links (they go)", links(w) == {} and "LIB=(unset)" in log, (links(w), log))
        w = world("typo", patched=True)
        log = run(w, "moltenvk-patch")
        check("any other word: Vulkan stays off, and the log names the three that count",
              links(w) == {} and "LIB=(unset)" in log and "vulkan=moltenvk-patch is not moltenvk, moltenvk-patched or kosmickrisp: Vulkan stays off" in log, log)
        w = world("kk", patched=True, kk=True)
        log = run(w, "kosmickrisp")
        check("key kosmickrisp with the patched library in the bundle: KosmicKrisp, as before",
              "LIB=" + str(w / "bundle/gl/libvulkan_kosmickrisp.dylib") in log and "patched" not in log.lower(), log)

# ---- 2b. Zink's choice of library: the block of zink_init, compiled and run
with tempfile.TemporaryDirectory(prefix="bcd-mvkp-zink-") as tmp:
    tmp = Path(tmp)
    (tmp / "zink.c").write_text('''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define ERR(...) printf(__VA_ARGS__)
int main(void)
{
    char path[4096];
    const char *dir = "/bundle/gl";
''' + block + '''
    printf("PATH=%s\\n", path);
    return 0;
}
''')
    r = subprocess.run(["clang", "-Wall", "-Werror", str(tmp / "zink.c"), "-o", str(tmp / "zink")], capture_output=True, text=True)
    check("the library choice of zink_init compiles on its own for the host", r.returncode == 0, r.stderr)
    if r.returncode == 0:
        def zink_run(value, zink_vk=None):
            env = {k: v for k, v in os.environ.items() if k not in ("MADEIRA_VULKAN_LIBRARY", "MADEIRA_ZINK_VULKAN")}
            if value is not None:
                env["MADEIRA_VULKAN_LIBRARY"] = value
            if zink_vk is not None:
                env["MADEIRA_ZINK_VULKAN"] = zink_vk
            return subprocess.run([str(tmp / "zink")], capture_output=True, text=True, env=env).stdout

        plain_out = "[winios-gl] zink Vulkan library: libMoltenVK.dylib\nPATH=/bundle/gl/libMoltenVK.dylib\n"
        check("Zink: no Vulkan library exported, an empty one, the plain one, KosmicKrisp's, or a name that only ends alike: the plain library and the old log line, byte for byte",
              all(zink_run(v) == plain_out for v in (None, "", "/app/gl/libMoltenVK.dylib", "/app/gl/libvulkan_kosmickrisp.dylib", "/app/gl/xlibMoltenVK_patched.dylib",
                                                      "libMoltenVK_patched.dylib")), [zink_run(v) for v in (None, "", "libMoltenVK_patched.dylib")])
        out = zink_run("/private/var/containers/Bundle/Application/X/BCD.app/gl/libMoltenVK_patched.dylib")
        check("Zink: with the patched library exported (the session's `vulkan = moltenvk-patched`): the patched library of the bundle's gl folder, and a log line that says so",
              out == "[winios-gl] zink Vulkan library: libMoltenVK_patched.dylib (the session's vulkan = moltenvk-patched: one MoltenVK in the process)\n"
                     "PATH=/bundle/gl/libMoltenVK_patched.dylib\n", out)
        kk = "/private/var/containers/Bundle/Application/X/BCD.app/gl/libvulkan_kosmickrisp.dylib"
        out = zink_run("/app/gl/libMoltenVK_patched.dylib", zink_vk="kosmickrisp")
        check("Zink: MADEIRA_ZINK_VULKAN=kosmickrisp in a patched session cannot move Zink off the session's MoltenVK: the patched library, and the log says what the key needs",
              out == "[winios-gl] zink Vulkan library: libMoltenVK_patched.dylib (the session's vulkan = moltenvk-patched: one MoltenVK in the process; "
                     "MADEIRA_ZINK_VULKAN=kosmickrisp needs vulkan = kosmickrisp on in this session)\nPATH=/bundle/gl/libMoltenVK_patched.dylib\n", out)
        out = zink_run(kk, zink_vk="kosmickrisp")
        check("Zink: the X-Plane 12 route (MADEIRA_ZINK_VULKAN=kosmickrisp in a kosmickrisp session) is what it was: Zink on the session's KosmicKrisp",
              out == "[winios-gl] zink Vulkan library: libvulkan_kosmickrisp.dylib (MADEIRA_ZINK_VULKAN=kosmickrisp, the session's Vulkan)\nPATH=" + kk + "\n", out)
        out = zink_run(kk)
        check("Zink: a kosmickrisp session without MADEIRA_ZINK_VULKAN, and MADEIRA_ZINK_VULKAN without a Vulkan session, stay on the plain MoltenVK as before",
              out == plain_out and zink_run(None, zink_vk="kosmickrisp")
              == "[winios-gl] zink Vulkan library: libMoltenVK.dylib (MADEIRA_ZINK_VULKAN=kosmickrisp needs vulkan = kosmickrisp on in this session)\n"
                 "PATH=/bundle/gl/libMoltenVK.dylib\n", (out, zink_run(None, zink_vk="kosmickrisp")))

# ---- 2c. the packaging check, against made-up packages
if ios:
    with tempfile.TemporaryDirectory(prefix="bcd-mvkp-pkg-") as tmp:
        tmp = Path(tmp)
        (tmp / "tools").mkdir()
        shutil.copy(R / "tools/check-vulkan-shipped.py", tmp / "tools/check-vulkan-shipped.py")
        gl_dir = tmp / "app/Madeira/gl"
        gl_dir.mkdir(parents=True)

        def dylib(path, install, exports=("vkGetInstanceProcAddr", "vkGetDeviceProcAddr"), pad=1_200_000, arch="arm64"):
            src = tmp / "x.c"
            src.write_text("".join(f"void *{e}(void *a, const char *b) {{ return 0; }}\n" for e in exports)
                           + f"const char bcd_pad[{pad}] = {{1}};\n")
            r = subprocess.run(["xcrun", "-sdk", "iphoneos", "clang", "-arch", arch, "-miphoneos-version-min=15.0", "-dynamiclib", str(src), "-install_name", install,
                                "-o", str(path)], capture_output=True, text=True)
            assert r.returncode == 0, r.stderr

        def lines():
            r = subprocess.run([sys.executable, str(tmp / "tools/check-vulkan-shipped.py")], capture_output=True, text=True)
            return [l for l in r.stdout.splitlines() if "libMoltenVK_patched" in l or "patched MoltenVK" in l]

        dylib(gl_dir / "libMoltenVK.dylib", "@rpath/libMoltenVK.dylib", pad=1_000_000)
        none = lines()
        dylib(gl_dir / "libMoltenVK_patched.dylib", "@rpath/libMoltenVK_patched.dylib")
        (gl_dir / "libMoltenVK_patched.version").write_text("v1.4.2+bcd-patched.0123456789ab spirv-cross=aa217aeb\n")
        good = lines()
        (gl_dir / "libMoltenVK_patched.version").unlink()
        no_version = lines()
        (gl_dir / "libMoltenVK_patched.version").write_text("v\n")
        shutil.copy(gl_dir / "libMoltenVK.dylib", gl_dir / "libMoltenVK_patched.dylib")
        same = lines()
        dylib(gl_dir / "libMoltenVK_patched.dylib", "@rpath/libMoltenVK.dylib")
        wrong_id = lines()
        dylib(gl_dir / "libMoltenVK_patched.dylib", "@rpath/libMoltenVK_patched.dylib", exports=("vkGetInstanceProcAddr",))
        no_entry = lines()
        dylib(gl_dir / "libMoltenVK_patched.dylib", "@rpath/libMoltenVK_patched.dylib", pad=1000)
        small = lines()
        dylib(gl_dir / "libMoltenVK_patched.dylib", "@rpath/libMoltenVK_patched.dylib")
        (gl_dir / "libMoltenVK_patched.dylib.tmp").write_text("half")
        tmp_left = lines()
        (gl_dir / "libMoltenVK_patched.dylib.tmp").unlink()
        (gl_dir / "libMoltenVK_patched.dylib").unlink()
        (gl_dir / "libMoltenVK_patched.version").unlink()
        absent = lines()
        check("the packaging check: no patched library is fine; a whole one is fine; a missing version file, the plain library's bytes, a wrong install name, a missing entry "
              "point, a tiny file and a leftover .tmp are each refused by their own line",
              none == [] and absent == [] and good == []
              and len(no_version) == 1 and "libMoltenVK_patched.version is missing" in no_version[0]
              and any("is the plain libMoltenVK.dylib under another name" in l for l in same)
              and len(wrong_id) == 1 and "install name @rpath/libMoltenVK.dylib, want @rpath/libMoltenVK_patched.dylib" in wrong_id[0]
              and len(no_entry) == 1 and "does not export _vkGetDeviceProcAddr" in no_entry[0]
              and len(small) == 1 and "is only" in small[0]
              and len(tmp_left) == 1 and ".tmp is in the package" in tmp_left[0],
              (none, good, no_version, same, wrong_id, no_entry, small, tmp_left, absent))
else:
    print("skip the packaging runs (no iOS SDK)")

# ---- 2d. the build script, in a scratch tree against stand-in sources: the SPIRV-Cross check, the dependency stamp, the staging, a failed build
with tempfile.TemporaryDirectory(prefix="bcd-mvkp-build-") as tmp:
    tmp = Path(tmp)
    genv = {k: v for k, v in os.environ.items() if not k.startswith("GIT_CONFIG")}
    genv.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

    def g(*a, cwd):
        return subprocess.run(["git", "-C", str(cwd), *a], capture_output=True, text=True, env=genv).stdout.strip()

    spc, src, out = tmp / "spirv-cross", tmp / "moltenvk", tmp / "out"
    for repo in (spc, src):
        repo.mkdir()
        g("init", "-q", cwd=repo)
    for n in ("upstream", "bcd"):
        (spc / "f").write_text(n)
        g("add", "f", cwd=spc)
        g("commit", "-q", "-m", n, cwd=spc)
    (src / "ExternalRevisions").mkdir()
    (src / "ExternalRevisions/SPIRV-Cross_repo_revision").write_text(g("rev-parse", "HEAD~1", cwd=spc) + "\n")
    (src / "ExternalRevisions/cereal_repo_revision").write_text("c" * 40 + "\n")
    (src / "fetchDependencies").write_text('#!/bin/sh\n[ "$1 $2" = "--ios --spirv-cross-root" ] || exit 2\nmkdir -p External/build\necho fetch >> "$BCD_TEST_LOG"\n')
    (src / "fetchDependencies").chmod(0o755)
    g("add", "-A", cwd=src)
    g("commit", "-q", "-m", "moltenvk", cwd=src)
    shim = tmp / "shim"
    shim.mkdir()
    (shim / "make").write_text('#!/bin/sh\n[ "$1" = ios ] || exit 2\n[ -z "$BCD_TEST_MAKE_FAILS" ] || exit 1\n'
                               'd=Package/Release/MoltenVK/dynamic/MoltenVK.xcframework/ios-arm64/MoltenVK.framework\nmkdir -p "$d"\ncp "$BCD_TEST_STANDIN" "$d/MoltenVK"\n'
                               'echo make >> "$BCD_TEST_LOG"\n')
    (shim / "xcodebuild").write_text('#!/bin/sh\necho "xcodebuild must not run in this test" >&2\nexit 99\n')
    for f in shim.iterdir():
        f.chmod(0o755)
    (tmp / "stand-in.c").write_text("void *vkGetInstanceProcAddr(void *i, const char *n) { return 0; }\nvoid *vkGetDeviceProcAddr(void *d, const char *n) { return 0; }\n")
    subprocess.run(["clang", "-dynamiclib", str(tmp / "stand-in.c"), "-install_name", "@rpath/MoltenVK.framework/MoltenVK", "-o", str(tmp / "stand-in.dylib")], check=True)
    log = tmp / "log"
    env = dict(genv, PATH=f"{shim}:{os.environ['PATH']}", BCD_TEST_STANDIN=str(tmp / "stand-in.dylib"), BCD_TEST_LOG=str(log),
               MOLTENVK_PATCHED_SRC=str(src), MOLTENVK_PATCHED_SPIRV_CROSS_SRC=str(spc), MOLTENVK_PATCHED_OUT=str(out))
    env.pop("BCD_TEST_MAKE_FAILS", None)
    env.pop("MOLTENVK_JOBS", None)

    def build(**extra):
        return subprocess.run(["bash", str(R / "build/moltenvk-ios/build-patched.sh")], capture_output=True, text=True, env={**env, **extra}, cwd=tmp)

    log.write_text("")
    r1 = build()
    lib = out / "libMoltenVK_patched.dylib"
    ident = subprocess.run(["otool", "-D", str(lib)], capture_output=True, text=True).stdout.split() if lib.is_file() else []
    check("the script, first run: the dependencies fetched once, the library staged under its own name and install name with its version file, nothing else",
          r1.returncode == 0 and log.read_text().split() == ["fetch", "make"] and "@rpath/libMoltenVK_patched.dylib" in ident
          and re.fullmatch(r"v1\.4\.2\+bcd-patched\.[0-9a-f]{12} spirv-cross=[0-9a-f]{8}\n",
                           (out / "libMoltenVK_patched.version").read_text() if lib.is_file() else "")
          and sorted(p.name for p in out.iterdir()) == ["libMoltenVK_patched.dylib", "libMoltenVK_patched.version"],
          (r1.returncode, log.read_text(), r1.stderr[-1500:]))
    log.write_text("")
    r2 = build()
    check("a second run with the same pins does not fetch the dependencies again", r2.returncode == 0 and log.read_text().split() == ["make"],
          (r2.returncode, log.read_text(), r2.stderr[-800:]))
    (spc / "f").write_text("bcd, changed")
    g("commit", "-q", "-am", "bcd changed", cwd=spc)
    log.write_text("")
    r3 = build()
    check("a SPIRV-Cross whose base is not the revision MoltenVK names is refused before anything is built",
          r3.returncode != 0 and "the patched MoltenVK wants SPIRV-Cross" in r3.stderr and log.read_text() == "", (r3.returncode, r3.stderr[-600:]))
    g("reset", "-q", "--hard", "HEAD~1", cwd=spc)
    (spc / "f").write_text("bcd, another")
    g("commit", "-q", "--amend", "-am", "bcd another", cwd=spc)
    log.write_text("")
    r4 = build()
    check("another SPIRV-Cross commit on the same base fetches the dependencies again", r4.returncode == 0 and log.read_text().split() == ["fetch", "make"],
          (r4.returncode, log.read_text(), r4.stderr[-600:]))
    lib.unlink()
    (out / "libMoltenVK_patched.version").unlink()
    r5 = build(BCD_TEST_MAKE_FAILS="1")
    check("a failing MoltenVK build: the script fails and leaves no library, no version file and no .tmp (the make step then only warns)",
          r5.returncode != 0 and list(out.iterdir()) == [], (r5.returncode, [p.name for p in out.iterdir()]))

print("PASS: patched MoltenVK" if ok else "FAILED: patched MoltenVK")
sys.exit(0 if ok else 1)
