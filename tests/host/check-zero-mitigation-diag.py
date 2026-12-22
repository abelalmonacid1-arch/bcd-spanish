#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""kernelbase-optin.dll says what GetProcessMitigationPolicy did and exports SetProcessValidCallTargets
(night round 2026-11-11, G5 S7; Glyphica 8YHNJ0: ChakraCore failed fast with the key set AND the fork's kernelbase in force).

The change is committed in the wine variant worktree build/src/wine-pe-zero-mitigation-diag (build/pins.txt). Checks:
  - tools/verify-kernelbase-optin.py accepts exactly the shipped kernelbase's exports plus SetProcessValidCallTargets and nothing else;
  - with the worktree (skipped without one): kernelbase.spec differs from the wine submodule's only in the commented stub becoming an export;
    the real functions, extracted from the worktree's process.c and run on the host with stubs: key off: the buffer is untouched and the line
    says enabled=0 zeroed=0; key 1: a buffer of 1 to 16 bytes is zeroed and the line says enabled=1 zeroed=1 first_dword=00000000; a NULL
    buffer is left alone; 8 lines a process at most; SetProcessValidCallTargets answers TRUE; process.c compiles for arm64ec with the build's
    own flags with no warning (the Mac).
"""
from pathlib import Path
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


MARKER = "madeira-bcd: zero-mitigation-diag"
PROCESS = "dlls/kernelbase/process.c"
SPEC = "dlls/kernelbase/kernelbase.spec"
SPEC_OLD = "# @ stub SetProcessValidCallTargets\n"
SPEC_NEW = "@ stdcall SetProcessValidCallTargets(ptr ptr ptr long ptr)\n"

vspec = importlib.util.spec_from_file_location("verifykb", root / "tools/verify-kernelbase-optin.py")
V = importlib.util.module_from_spec(vspec)
vspec.loader.exec_module(V)
shipped_names = {"CreateFileW", "GetProcessMitigationPolicy", "SetProcessWorkingSetSizeEx"}
marker = V.MARKER.encode("utf-16-le")


def verdict(built_names, built_machine=0x8664, data=marker, shipped=shipped_names):
    answers = {"built": (data, built_machine, set(built_names)), "shipped": (b"", 0x8664, set(shipped))}
    V._kb.pe_exports = lambda path: answers[path]
    return V.problems("built", "shipped")[0]


check("the verifier accepts the shipped exports", verdict(shipped_names) == [])
check("...accepts them plus SetProcessValidCallTargets", verdict(shipped_names | {"SetProcessValidCallTargets"}) == [])
check("...refuses any other extra export", len(verdict(shipped_names | {"SetProcessValidCallTargets", "Foo"})) == 1)
check("...refuses a missing export even with the extra one", len(verdict((shipped_names - {"CreateFileW"}) | {"SetProcessValidCallTargets"})) == 1)
check("...still refuses a DLL without the key's name and one for another machine",
      len(verdict(shipped_names, data=b"")) == 1 and len(verdict(shipped_names, built_machine=0xaa64)) == 1)

wine = root / "build/src/wine-pe-zero-mitigation-diag"
if not ((wine / PROCESS).is_file() and (wine / SPEC).is_file()):
    print("skip: no build/src/wine-pe-zero-mitigation-diag (tools/src.sh wine-pe-zero-mitigation-diag)")
    print("PASS: kernelbase-optin diagnostic" if ok else "FAILED: kernelbase-optin diagnostic")
    sys.exit(0 if ok else 1)

patched_p = (wine / PROCESS).read_text()
patched_s = (wine / SPEC).read_text()
check("process.c carries the diagnostic", MARKER in patched_p)
pinned_spec = root / "wine" / SPEC
if pinned_spec.is_file():
    check("kernelbase.spec: the commented stub becomes an export and nothing else differs from the wine submodule",
          patched_s == pinned_spec.read_text().replace(SPEC_OLD, SPEC_NEW, 1) and SPEC_NEW in patched_s)
with tempfile.TemporaryDirectory(prefix="madeira-zmdiag-") as tmp:
    tmp = Path(tmp)
    cc = shutil.which("cc") or shutil.which("clang")
    if not cc:
        print("skip: no C compiler here")
    else:
        def grab(src, start):
            i = src.index(start)
            return src[i:src.index("\n}\n", i) + 3]

        enabled_fn = grab(patched_p, "static BOOL zero_mitigation_policy_enabled(void)")
        policy_fn = patched_p[patched_p.index("BOOL WINAPI /* DECLSPEC_HOTPATCH */ GetProcessMitigationPolicy("):]
        policy_fn = policy_fn[:policy_fn.index("\n}\n") + 3]
        valid_fn = grab(patched_p, "BOOL WINAPI SetProcessValidCallTargets(")
        harness = r'''
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
typedef int BOOL; typedef unsigned int DWORD; typedef int LONG; typedef unsigned int ULONG; typedef unsigned short WCHAR;
typedef void *HANDLE; typedef unsigned long SIZE_T; typedef int PROCESS_MITIGATION_POLICY;
#define WINAPI
#define TRUE 1
#define FALSE 0
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define InterlockedIncrement(p) (++*(p))
static void fixme(const char *fmt, ...);
#define FIXME(...) fixme(__VA_ARGS__)
#include <stdarg.h>
static void fixme(const char *fmt, ...)
{
    char f[512]; char *o = f; const char *p = fmt; va_list ap;
    while (*p && o < f + sizeof(f) - 8)
    {
        if (!strncmp(p, "%Iu", 3)) { memcpy(o, "%zu", 3); o += 3; p += 3; }
        else if (!strncmp(p, "%08lx", 5)) { memcpy(o, "%08x", 4); o += 4; p += 5; }
        else if (!strncmp(p, "%lu", 3)) { memcpy(o, "%u", 2); o += 2; p += 3; }
        else *o++ = *p++;
    }
    *o = 0;
    va_start(ap, fmt); vprintf(f, ap); va_end(ap);
}
static DWORD last_error = 5;
static const char *env_value;
static DWORD GetLastError(void) { return last_error; }
static void SetLastError(DWORD e) { last_error = e; }
static DWORD GetEnvironmentVariableW(const WCHAR *name, WCHAR *buf, DWORD size)
{
    size_t i, n;
    if (!env_value) { last_error = 203; return 0; }
    n = strlen(env_value);
    if (n + 1 > size) return (DWORD)(n + 1);
    for (i = 0; i < n; i++) buf[i] = (unsigned char)env_value[i];
    buf[n] = 0;
    return (DWORD)n;
}
@ENABLED@
@POLICY@
@VALID@
int main(int argc, char **argv)
{
    unsigned char buf[40];
    size_t length = (size_t)atoi(argv[2]);
    int mode = atoi(argv[3]), i, calls = mode == 2 ? 12 : 1, r = 0;
    env_value = strcmp(argv[1], "UNSET") ? argv[1] : NULL;
    memset(buf, 0xA5, sizeof(buf));
    for (i = 0; i < calls; i++) r = GetProcessMitigationPolicy((HANDLE)-1, 7, mode == 1 ? NULL : buf, length);
    printf("ret=%d buf0=%02x\n", r, buf[0]);
    if (mode == 3) printf("valid=%d\n", SetProcessValidCallTargets((HANDLE)-1, (void *)0x1000, 0x1000, 1, NULL));
    return 0;
}
'''.replace("@ENABLED@", enabled_fn).replace("@POLICY@", policy_fn).replace("@VALID@", valid_fn)
        (tmp / "h.c").write_text(harness)
        b = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wno-unused-function", "-fshort-wchar", "-o", str(tmp / "h"), str(tmp / "h.c")], capture_output=True, text=True)
        check("the functions compile on the host with stubs", b.returncode == 0, b.stderr[-1500:])
        if b.returncode == 0:
            def run(env, length, mode=0):
                p = subprocess.run([str(tmp / "h"), env, str(length), str(mode)], capture_output=True, text=True)
                return p.stdout.splitlines()
            out = run("1", 4)
            check("key 1, 4 bytes: zeroed, the line says so with first_dword=00000000",
                  out[-1] == "ret=1 buf0=00" and "ZERO_MITIGATION_POLICY enabled=1 zeroed=1 policy=7 length=4 first_dword=00000000" in "\n".join(out), out)
            out = run("UNSET", 4)
            check("key unset: nothing zeroed, the line says enabled=0 zeroed=0 and the stack garbage it saw",
                  out[-1] == "ret=1 buf0=a5" and "enabled=0 zeroed=0 policy=7 length=4 first_dword=a5a5a5a5" in "\n".join(out), out)
            out = run("0", 4)
            check("key 0 or any other value: as unset", out[-1] == "ret=1 buf0=a5" and "enabled=0 zeroed=0" in "\n".join(out), out)
            out = run("1", 17)
            check("key 1, a length above 16: left alone, zeroed=0", out[-1] == "ret=1 buf0=a5" and "enabled=1 zeroed=0 policy=7 length=17" in "\n".join(out), out)
            out = run("1", 4, 1)
            check("a NULL buffer: left alone, first_dword=0, no crash", out[-1].startswith("ret=1") and "first_dword=00000000" in "\n".join(out), out)
            out = run("1", 4, 2)
            check("12 calls: the original line each time, the new one 8 times at most",
                  len([l for l in out if "ZERO_MITIGATION_POLICY enabled" in l]) == 8 and len([l for l in out if l.endswith("stub")]) == 12, len(out))
            out = run("1", 4, 3)
            check("SetProcessValidCallTargets answers TRUE", out[-1] == "valid=1", out)

    # the PE compile for the optin DLL's own target (arm64ec) with the build's flags
    mingw = Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin"
    bd = Path.home() / "madeira-bcd/wine/build-arm64ec"
    if not (mingw / "arm64ec-w64-mingw32-clang").is_file() or not (bd / "include").is_dir():
        print("skip: the arm64ec compile needs llvm-mingw and the full tree's wine/build-arm64ec (the Mac)")
    else:
        f = tmp / "process.c"
        f.write_text(patched_p)
        env = dict(os.environ, PATH=str(mingw) + os.pathsep + os.environ["PATH"])
        cmd = ["arm64ec-w64-mingw32-clang", "-D__STDC__", "-c", "-o", str(tmp / "p.o"), str(f), "-I" + str(bd / "dlls/kernelbase"), "-I" + str(wine / "dlls/kernelbase"),
               "-I" + str(bd / "include"), "-I" + str(wine / "include"), "-I" + str(wine / "include/msvcrt"), "-D_MSVCR_VER=0", "-D__WINESRC__", "-DWINBASEAPI=",
               "-DWINADVAPI=", "-DWINUSERAPI=", "-DWINSHLWAPI=", "-D__WINE_PE_BUILD", "-Wall", "-target", "arm64ec-windows", "-fuse-ld=lld", "--no-default-config",
               "-fno-strict-aliasing", "-Wdeclaration-after-statement", "-Wempty-body", "-Wignored-qualifiers", "-Winit-self", "-Wno-microsoft-enum-forward-reference",
               "-Wstrict-prototypes", "-Wtype-limits", "-Wunused-but-set-parameter", "-Wvla", "-Wwrite-strings", "-Wpointer-arith", "-Wabsolute-value",
               "-ffunction-sections", "-fasync-exceptions", "-ffp-exception-behavior=maytrap", "-O2"]
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
        check("process.c compiles for arm64ec with the build's flags (no error, no warning)", r.returncode == 0 and not r.stderr.strip(), r.stderr[-800:])

print("PASS: kernelbase-optin diagnostic" if ok else "FAILED: kernelbase-optin diagnostic")
sys.exit(0 if ok else 1)
