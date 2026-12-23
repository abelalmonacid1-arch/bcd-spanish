#!/usr/bin/env python3
"""MADEIRA_SRV_FGETPATH (wineserver); no Wine runs.

Horizon Zero Dawn on build 493 (2026-10-11 11:10) spent its menu and its first
minutes of play on our own file naming: the server named each file it opened
with realpath (~0.5 ms a file), ~1000 shader-cache files a second, on a
performance core.
"""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
FD = ROOT / "build/wineserver/fd_ios.c"

failures = []


def check(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        failures.append(what)


def func_body(src, signature):
    i = src.find(signature)
    if i < 0:
        return ""
    j = src.find("{", i)
    depth = 0
    for k in range(j, len(src)):
        if src[k] == "{":
            depth += 1
        elif src[k] == "}":
            depth -= 1
            if depth == 0:
                return src[i:k + 1]
    return ""


fd = FD.read_text(encoding="utf-8")
fn = func_body(fd, "static char *srv_open_fd_name( int unix_fd, const char *path )")
check(bool(fn), "srv_open_fd_name found")

# Compile the function on this host with a stand-in fcntl that returns a fixed path.
cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
if cc:
    tmp = Path(tempfile.mkdtemp(prefix="quietlog-"))
    harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
#define F_GETPATH 50
static int fake_fail;
static int fake_fcntl(int fd, int cmd, char *buf) {
    if (cmd != F_GETPATH || fake_fail) return -1;
    snprintf(buf, PATH_MAX, "/private/var/fgetpath/%d", fd);
    return 0;
}
#define fcntl fake_fcntl
#define realpath fake_realpath
static char *fake_realpath(const char *p, char *r) { (void)r; char *s = malloc(strlen(p) + 10); sprintf(s, "REAL:%s", p); return s; }
volatile int g_madeira_srv_fgetpath;
FUNC
int main(int argc, char **argv) {
    char *n;
    g_madeira_srv_fgetpath = argv[1][0] == '1';
    fake_fail = argv[2][0] == '1';
    n = srv_open_fd_name(7, "/var/x/file");
    puts(n);
    free(n);
    return 0;
}
'''.replace("FUNC", fn)
    (tmp / "h.c").write_text(harness)
    r = subprocess.run([cc, "-o", str(tmp / "h"), str(tmp / "h.c")], capture_output=True, text=True)
    check(r.returncode == 0, "srv_open_fd_name compiles on the host" + ("" if r.returncode == 0 else ": " + r.stderr[-300:]))
    if r.returncode == 0:
        def run(on, fail):
            return subprocess.run([str(tmp / "h"), "1" if on else "0", "1" if fail else "0"],
                                  capture_output=True, text=True).stdout.strip()
        check(run(False, False) == "REAL:/var/x/file", "switch off: realpath")
        check(run(True, False) == "/private/var/fgetpath/7", "switch on: the descriptor's F_GETPATH path")
        check(run(True, True) == "REAL:/var/x/file", "switch on, F_GETPATH failing: realpath")
    shutil.rmtree(tmp, ignore_errors=True)
else:
    print("SKIP host compile of srv_open_fd_name (no C compiler)")

print()
if failures:
    print("%d check(s) failed" % len(failures))
    sys.exit(1)
print("all checks passed")
