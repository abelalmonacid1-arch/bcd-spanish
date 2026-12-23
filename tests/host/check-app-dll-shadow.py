#!/usr/bin/env python3
"""env.MADEIRA_APP_DLL_SHADOW: named app-local x64 DLLs are refused like ucrtbase.dll.

Crysis 3 Remastered (build 547, log 2026-10-15 15:08:17) ships Microsoft's x64
vcruntime140.dll beside its exe but not msvcp140.dll. Wine's ARM64EC
msvcp140.dll (sysx64) then imported that x64 memcpy through a stub without an
exit thunk and branched to its own MZ header (c000001d, "MSVCP140.dll failed
to initialize"). build/ntdll-unix/virtual_ios.c's ios_ucrt_shadow_refused
gains an opt-in list: a plain x64 image named there, outside \\windows\\, is
reported as not loadable, so the loader binds the system's.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
src = (R / "build/ntdll-unix/virtual_ios.c").read_text()
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok = ok and bool(cond)


def cut(start, end_marker="\n}\n"):
    i = src.index(start)
    return src[i:src.index(end_marker, i) + len(end_marker)]


helpers = (cut("static BOOL ios_app_dll_listed(") + "\n" + cut("static BOOL ios_path_in_windows(") + "\n"
           + cut("static BOOL ios_path_in_system32("))

cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    print("SKIP host compile: no C compiler")
else:
    harness = r'''
#include <stdio.h>
#include <string.h>
typedef unsigned short WCHAR, USHORT;
typedef int BOOL;
#define TRUE 1
#define FALSE 0
''' + helpers + r'''
static int fails;
static void W(WCHAR *out, const char *s) { while ((*out++ = (unsigned char)*s++)); }
static void listed(const char *list, const char *name, int want) {
    WCHAR w[128]; W(w, name);
    if (ios_app_dll_listed(list, w, (USHORT)strlen(name)) != want) { printf("listed(\"%s\", %s) != %d\n", list, name, want); fails++; }
}
static void inwin(const char *path, int want) {
    WCHAR w[256]; W(w, path);
    if (ios_path_in_windows(w, (USHORT)strlen(path)) != want) { printf("in_windows(%s) != %d\n", path, want); fails++; }
}
static void insys(const char *path, int want) {
    WCHAR w[256]; W(w, path);
    const char *last = strrchr(path, '\\'); const char *l2 = strrchr(path, '/');
    if (l2 > last) last = l2;
    USHORT off = (USHORT)(last ? last - path + 1 : 0);
    if (ios_path_in_system32(w, off) != want) { printf("in_system32(%s) != %d\n", path, want); fails++; }
}
int main(void) {
    listed("vcruntime140.dll", "vcruntime140.dll", 1);
    listed("vcruntime140.dll", "VCRUNTIME140.DLL", 1);
    listed("VCRuntime140.dll", "vcruntime140.dll", 1);
    listed("msvcp140.dll;vcruntime140.dll", "vcruntime140.dll", 1);
    listed("msvcp140.dll, vcruntime140.dll", "vcruntime140.dll", 1);
    listed(" ;vcruntime140.dll; ", "vcruntime140.dll", 1);
    listed("vcruntime140.dll;vcruntime140_1.dll", "vcruntime140_1.dll", 1);
    listed("vcruntime140.dll", "vcruntime140_1.dll", 0);
    listed("vcruntime140_1.dll", "vcruntime140.dll", 0);
    listed("vcruntime140", "vcruntime140.dll", 0);
    listed("vcruntime140.dll", "vcruntime140.dl", 0);
    listed("", "vcruntime140.dll", 0);
    listed(";;", "vcruntime140.dll", 0);
    inwin("\\??\\C:\\windows\\sysx64\\vcruntime140.dll", 1);
    inwin("\\??\\C:\\WINDOWS\\System32\\vcruntime140.dll", 1);
    inwin("\\??\\unix/private/var/x/drive_c/windows/system32/a.dll", 1);
    inwin("\\??\\C:\\Program Files (x86)\\Steam\\steamapps\\common\\Crysis3Remastered\\Bin64\\vcruntime140.dll", 0);
    inwin("\\??\\C:\\Program Files\\WindowsApps\\x\\vcruntime140.dll", 0);
    inwin("\\??\\C:\\Games\\mywindows\\vcruntime140.dll", 0);
    inwin("\\windows", 0);
    /* build 580: directly in system32, and only there */
    insys("\\??\\C:\\windows\\system32\\vcruntime140.dll", 1);
    insys("\\??\\C:\\WINDOWS\\System32\\VCRUNTIME140.DLL", 1);
    insys("\\??\\unix/private/var/x/drive_c/windows/system32/vcruntime140.dll", 1);
    insys("\\windows\\system32\\a.dll", 1);
    insys("\\??\\C:\\windows\\sysx64\\vcruntime140.dll", 0);
    insys("\\??\\C:\\windows\\syswow64\\vcruntime140.dll", 0);
    insys("\\??\\C:\\windows\\system32\\drivers\\vcruntime140.dll", 0);
    insys("\\??\\C:\\windows\\system32\\wbem\\a.dll", 0);
    insys("\\??\\C:\\windows\\system\\vcruntime140.dll", 0);
    insys("\\??\\C:\\Games\\mywindows\\system32\\vcruntime140.dll", 0);
    insys("\\??\\C:\\Games\\windows\\system32x\\vcruntime140.dll", 0);
    insys("\\??\\C:\\Program Files (x86)\\Steam\\steamapps\\common\\Crysis3Remastered\\Bin64\\vcruntime140.dll", 0);
    insys("system32\\a.dll", 0);
    insys("a.dll", 0);
    printf("%s\n", fails ? "HARNESS FAILED" : "harness ok");
    return fails != 0;
}
'''
    with tempfile.TemporaryDirectory() as tmp:
        c = os.path.join(tmp, "t.c")
        exe = os.path.join(tmp, "t")
        open(c, "w").write(harness)
        b = subprocess.run([cc, "-std=c99", "-Wall", "-Werror", "-fsanitize=address,undefined", c, "-o", exe],
                           capture_output=True, text=True)
        if b.returncode:
            b = subprocess.run([cc, "-std=c99", "-Wall", "-Werror", c, "-o", exe], capture_output=True, text=True)
        check("the helpers compile on the host", b.returncode == 0)
        if b.returncode == 0:
            r = subprocess.run([exe], capture_output=True, text=True)
            print(r.stdout.strip())
            check("names match whole, in any case, with ; , or spaces between; \\windows\\ paths are recognised",
                  r.returncode == 0)
        else:
            print(b.stderr[-2000:])


print("PASS: app dll shadow" if ok else "FAILED: app dll shadow")
sys.exit(0 if ok else 1)
