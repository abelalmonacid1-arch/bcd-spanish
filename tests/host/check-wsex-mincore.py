#!/usr/bin/env python3
"""wsex-mincore: ios_wsex_mincore_on (build/ntdll-unix/virtual_ios.c), the
env.MADEIRA_WSEX_MINCORE switch, compiled and run on this host: unset, empty or
0 = off, 1 = on, and the environment is read once; no Wine runs.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
VIRT = ROOT / "build/ntdll-unix/virtual_ios.c"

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


virt = VIRT.read_text(encoding="utf-8")

on_fn = func_body(virt, "static int ios_wsex_mincore_on( void )")
harness = r'''
#include <stdio.h>
#include <stdlib.h>
static int getenvs;
static char *h_getenv( const char *n ) { getenvs++; return getenv( n ); }
#define getenv h_getenv
''' + on_fn + r'''
int main( void ) { int a = ios_wsex_mincore_on(), b = ios_wsex_mincore_on(); printf( "%d %d %d\n", a, b, getenvs ); return 0; }
'''
cc = os.environ.get("CC", "cc")
with tempfile.TemporaryDirectory(prefix="madeira-wsex-") as t:
    c = Path(t) / "w.c"
    exe = Path(t) / "w"
    c.write_text(harness)
    r = subprocess.run([cc, "-std=gnu11", "-Wall", "-Werror", str(c), "-o", str(exe)], capture_output=True, text=True)
    check(r.returncode == 0, "ios_wsex_mincore_on compiles on this host" + ("" if not r.returncode else ": " + r.stderr[-500:]))
    if not r.returncode:
        clean = {k: v for k, v in os.environ.items() if not k.startswith("MADEIRA_")}
        for val, want in ((None, "0 0 1"), ("", "0 0 1"), ("0", "0 0 1"), ("1", "1 1 1")):
            env = dict(clean, **({"MADEIRA_WSEX_MINCORE": val} if val is not None else {}))
            o = subprocess.run([str(exe)], capture_output=True, text=True, env=env)
            check(o.stdout.strip() == want, "MADEIRA_WSEX_MINCORE=%r -> %s (env read once)" % (val, o.stdout.strip()))


if failures:
    print("FAILED: %d" % len(failures))
    sys.exit(1)
print("OK")
