#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The wineserver names the object a failed open asked for (night round 2026-11-11, A1 S4; Horizon Zero Dawn in BCD Dock:
"SteamAPI_Init() failed; create pipe failed." and no log says which object the library could not open).
"""
from pathlib import Path
import os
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


wine = None
for cand in (root / "wine", Path(os.environ.get("WINE_SRC", "/nonexistent")), Path.home() / "madeira-bcd/wine"):
    if (cand / "server/object.c").is_file():
        wine = cand
        break
if not wine:
    print("FAIL: wineserver object open trace: no wine source (check out the submodule or set WINE_SRC)")
    sys.exit(1)

after = (wine / "server/object.c").read_text()
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    helper = after[after.index("#ifdef WINE_IOS\n/* madeira-bcd obj-open-trace-v1"):]
    helper = helper[:helper.index("#endif\n") + len("#endif\n")]
    harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned short WCHAR;
typedef unsigned int data_size_t;
#define WINE_IOS 1
struct unicode_str { const WCHAR *str; data_size_t len; };
struct type_descr { struct unicode_str name; };
struct object_ops { struct type_descr *type; };
struct object;
struct object_name { struct object *parent; data_size_t len; WCHAR name[1]; };
struct object { struct object_name *name; };
struct process { unsigned int id; };
struct thread { unsigned int id; struct process *process; unsigned int error; };
static struct thread *current;
static unsigned int get_error(void) { return current ? current->error : 0; }
@HELPER@
static struct object *dir(struct object *parent, const char *s)
{
    size_t n = strlen(s), i;
    struct object_name *nm = calloc(1, sizeof(*nm) + n * 2);
    struct object *o = calloc(1, sizeof(*o));
    nm->parent = parent; nm->len = n * 2;
    for (i = 0; i < n; i++) nm->name[i] = (unsigned char)s[i];
    o->name = nm;
    return o;
}
static struct unicode_str us(const char *s, WCHAR *buf)
{
    struct unicode_str u; size_t i, n = strlen(s);
    for (i = 0; i < n; i++) buf[i] = (unsigned char)s[i];
    u.str = buf; u.len = n * 2; return u;
}
int main(int argc, char **argv)
{
    WCHAR b[256];
    static WCHAR ev[] = { 'E', 'v', 'e', 'n', 't' };
    struct type_descr tev = { { ev, sizeof(ev) } };
    struct object_ops ops = { &tev };
    struct process proc = { 0x50 };
    struct thread th = { 0x54, &proc, 0xc0000034 };
    struct object *bno = dir(dir(NULL, "BaseNamedObjects"), "Session1");
    struct unicode_str n1 = us("Global\\SteamClient_X", b), n2;
    int mode = atoi(argv[1]), i;
    current = &th;
    switch (mode)
    {
    case 0: madeira_obj_open_fail(bno, &ops, &n1, 0x80); break;
    case 1: /* no type, no directory, a non-ASCII character, no thread */
        b[0] = 'a'; b[1] = 0x20ac; b[2] = 'z'; n2.str = b; n2.len = 6;
        current = NULL;
        madeira_obj_open_fail(NULL, NULL, &n2, 0x40); break;
    case 2: for (i = 0; i < 300; i++) madeira_obj_open_fail(bno, &ops, &n1, 0x80); break;
    case 3: madeira_obj_open_fail(bno, &ops, &n1, 0x80); setenv("MADEIRA_OBJ_TRACE", "1", 1); madeira_obj_open_fail(bno, &ops, &n1, 0x80); break;
    }
    return 0;
}
'''
    (t / "h.c").write_text(harness.replace("@HELPER@", helper))
    cc = shutil.which("cc")
    b = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wno-unused-function", "-o", str(t / "h"), str(t / "h.c")], capture_output=True, text=True)
    check("the helper compiles on the host", b.returncode == 0, b.stderr[-1500:])
    if b.returncode == 0:
        def run(mode, key):
            env = dict(os.environ)
            env.pop("MADEIRA_OBJ_TRACE", None)
            if key is not None:
                env["MADEIRA_OBJ_TRACE"] = key
            return subprocess.run([str(t / "h"), str(mode)], capture_output=True, text=True, env=env).stderr.splitlines()
        check("key unset: nothing is printed", run(0, None) == [], run(0, None))
        check("key 0: nothing is printed", run(0, "0") == [], run(0, "0"))
        l = run(0, "1")
        check("key 1: one documented line (opener, type, directory path, name, status, attributes, counter)",
              l == ["[obj-open-fail] pid=0050 tid=0054 type=Event parent=\\BaseNamedObjects\\Session1 name=Global\\SteamClient_X status=c0000034 attrs=0x80 #1 rev=r652"], l)
        l = run(1, "1")
        check("no type and no directory print `-`, a non-ASCII character `?`, no thread pid/tid 0",
              l == ["[obj-open-fail] pid=0000 tid=0000 type=- parent=- name=a?z status=00000000 attrs=0x40 #1 rev=r652"], l)
        l = run(2, "1")
        check("200 lines at most", len(l) == 200 and l[-1].endswith("#200 rev=r652"), len(l))
        l = run(3, None)
        check("the key is read at every failed open: a value exported after the first failure counts from then on",
              len(l) == 1 and l[0].endswith("#1 rev=r652"), l)

print("PASS: wineserver object open trace" if ok else "FAIL: wineserver object open trace")
sys.exit(0 if ok else 1)
