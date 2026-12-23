#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Dock mirrors its Steam discovery entries into the registry view the game reads, and replays steam_api's five calls (night round 2026-11-11, X2 S1
and S4b; K7QKB6, 25C9NT, 9HEY99, NR2WGS, KQMTVT).
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


dock = next((d for d in (root / "madeira-dock", Path.home() / "madeira-bcd/madeira-dock") if (d / "src/launch.c").is_file()), None)
if dock is None:
    print("skip: the Dock source is not at hand (madeira-dock submodule)")
else:
    once = (dock / "src/launch.c").read_text()
    with tempfile.TemporaryDirectory(prefix="madeira-dock-steam-views-") as td:
        t = Path(td)

        helpers = once[once.index("struct view_dword {"):once.index("static volatile LONG interrupted;")]
        harness = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
typedef void *HKEY; typedef long LSTATUS; typedef unsigned int DWORD; typedef unsigned int REGSAM; typedef unsigned char BYTE; typedef int BOOL; typedef void *HANDLE;
#define ERROR_SUCCESS 0L
#define ERROR_FILE_NOT_FOUND 2L
#define REG_SZ 1
#define REG_DWORD 4
#define KEY_QUERY_VALUE 1
#define KEY_SET_VALUE 2
#define KEY_WOW64_32KEY 0x200
#define FALSE 0
#define INVALID_FILE_ATTRIBUTES 0xffffffffu
static HKEY HKEY_CURRENT_USER = (HKEY)1;
/* the toy registry: tree 0 is the plain key, tree 1 is Software\Wow6432Node; key 0 is ...\Valve\Steam\ActiveProcess, key 1 is ...\Valve\Steam */
struct val { int tree, key, used; wchar_t name[32]; DWORD type, size; unsigned char data[1100]; };
static struct val vals[64];
static int node, exists[2][2], alive_pid;
static int tree_of(REGSAM sam) { return (sam & KEY_WOW64_32KEY) && node ? 1 : 0; }
static int key_of(const wchar_t *p) { return !wcscmp(p, L"Software\\Valve\\Steam\\ActiveProcess") ? 0 : !wcscmp(p, L"Software\\Valve\\Steam") ? 1 : -1; }
static HKEY mk(int tree, int key) { return (HKEY)(uintptr_t)(0x100 + tree * 2 + key); }
static struct val *find(HKEY h, const wchar_t *name)
{
int tree = (int)(((uintptr_t)h - 0x100) / 2), key = (int)(((uintptr_t)h - 0x100) % 2);
for (int i = 0; i < 64; ++i) if (vals[i].used && vals[i].tree == tree && vals[i].key == key && !wcscmp(vals[i].name, name)) return &vals[i];
return NULL;
}
static LSTATUS RegOpenKeyExW(HKEY root, const wchar_t *path, DWORD o, REGSAM sam, HKEY *out)
{
(void)root; (void)o;
int tree = tree_of(sam), key = key_of(path);
if (key < 0 || !exists[tree][key]) { *out = NULL; return ERROR_FILE_NOT_FOUND; }
*out = mk(tree, key); return ERROR_SUCCESS;
}
static LSTATUS RegCreateKeyExW(HKEY root, const wchar_t *path, DWORD r, wchar_t *cls, DWORD opt, REGSAM sam, void *sa, HKEY *out, DWORD *disp)
{
(void)root; (void)r; (void)cls; (void)opt; (void)sa; (void)disp;
int tree = tree_of(sam), key = key_of(path);
exists[tree][key] = 1; *out = mk(tree, key); return ERROR_SUCCESS;
}
static LSTATUS RegQueryValueExW(HKEY h, const wchar_t *name, DWORD *res, DWORD *type, BYTE *data, DWORD *size)
{
(void)res;
struct val *v = find(h, name);
if (!v) return ERROR_FILE_NOT_FOUND;
*type = v->type; if (data && *size >= v->size) memcpy(data, v->data, v->size); *size = v->size; return ERROR_SUCCESS;
}
static LSTATUS RegSetValueExW(HKEY h, const wchar_t *name, DWORD r, DWORD type, const BYTE *data, DWORD size)
{
(void)r;
struct val *v = find(h, name);
if (!v) { for (int i = 0; i < 64 && !v; ++i) if (!vals[i].used) v = &vals[i]; v->used = 1; v->tree = (int)(((uintptr_t)h - 0x100) / 2); v->key = (int)(((uintptr_t)h - 0x100) % 2); wcscpy(v->name, name); }
v->type = type; v->size = size; memcpy(v->data, data, size); return ERROR_SUCCESS;
}
static LSTATUS RegDeleteValueW(HKEY h, const wchar_t *name) { struct val *v = find(h, name); if (v) v->used = 0; return ERROR_SUCCESS; }
static LSTATUS RegCloseKey(HKEY h) { (void)h; return ERROR_SUCCESS; }
static DWORD GetFileAttributesW(const wchar_t *p) { return wcsstr(p, L"gone") ? INVALID_FILE_ATTRIBUTES : 0x20; }
static DWORD GetEnvironmentVariableW(const wchar_t *n, wchar_t *b, DWORD s) { (void)n; (void)b; (void)s; return 0; }
static HANDLE OpenProcess(DWORD acc, BOOL inh, DWORD pid) { (void)acc; (void)inh; return (int)pid == alive_pid ? (HANDLE)0x77 : NULL; }
static BOOL GetExitCodeProcess(HANDLE h, DWORD *code) { (void)h; *code = 259; return 1; }
static BOOL CloseHandle(HANDLE h) { (void)h; return 1; }
''' + helpers + r'''
static void put_dword(int tree, int key, const wchar_t *n, DWORD v) { exists[tree][key] = 1; RegSetValueExW(mk(tree, key), n, 0, REG_DWORD, (const BYTE *)&v, 4); }
static void put_sz(int tree, int key, const wchar_t *n, const wchar_t *s) { exists[tree][key] = 1; RegSetValueExW(mk(tree, key), n, 0, REG_SZ, (const BYTE *)s, (DWORD)((wcslen(s) + 1) * 2)); }
static DWORD get_dword(int tree, int key, const wchar_t *n) { struct val *v = find(mk(tree, key), n); return v ? *(DWORD *)v->data : 0xdeadbeef; }
static void run(const char *label, int has_node, int stale)
{
memset(vals, 0, sizeof vals); memset(exists, 0, sizeof exists); node = has_node; alive_pid = 42;
/* the Dock's own publish into the plain key, and the seeded strings (BCD's prefix seeding) */
put_dword(0, 0, L"pid", 42); put_dword(0, 0, L"ActiveUser", 7);
put_sz(0, 0, L"SteamClientDll64", L"C:\\Steam\\steamclient64.dll"); put_sz(0, 0, L"SteamClientDll", L"C:\\Steam\\steamclient.dll");
put_sz(0, 1, L"SteamPath", L"C:\\Steam"); put_sz(0, 1, L"SteamExe", L"C:\\Steam\\steam.exe");
if (has_node && stale) {   /* a dead real client's tree: pid 260, ActiveUser 0, a path that is gone */
    put_dword(1, 0, L"pid", 260); put_dword(1, 0, L"ActiveUser", 0); put_sz(1, 0, L"SteamClientDll64", L"C:\\gone\\steamclient64.dll");
    put_sz(1, 1, L"SteamPath", L"c:/gone");
}
HKEY active = mk(0, 0);
struct view_mirror m = {0};
LSTATUS err = 0;
int pre = dock_steamapi_probe(42);
int bits = view_mirror_publish(&m, active, 42, 7, &err);
int post = dock_steamapi_probe(42);
int again = view_mirror_publish(&m, active, 42, 7, &err);
int view = has_node ? 1 : 0;   /* the tree a 32-bit reader lands in */
unsigned p32 = get_dword(view, 0, L"pid"), u32 = get_dword(view, 0, L"ActiveUser");
int created32 = exists[1][0] || exists[1][1];
view_mirror_restore(&m);
printf("%s|pre=%d bits=%d post=%d again=%d|p32=%u u32=%u made32=%d|after pid32=%u user32=%u plain=%u\n", label, pre, bits, post, again, p32, u32, created32,
       get_dword(view, 0, L"pid"), get_dword(view, 0, L"ActiveUser"), get_dword(0, 0, L"pid"));
}
int main(void)
{
run("A-nonode", 0, 0);
run("B-node", 1, 0);
run("C-stale", 1, 1);
return 0;
}
'''
        cc = shutil.which("cc") or shutil.which("clang")
        if cc:
            (t / "h.c").write_text(harness)
            b = subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-variable", "-Wno-unused-function", "-Wno-unused-parameter",
                                str(t / "h.c"), "-o", str(t / "h")], capture_output=True, text=True)
            check("the mirror and the probe build on the host over a toy registry (C11, warnings are errors)", b.returncode == 0, b.stderr[-1500:])
            if b.returncode == 0:
                out = subprocess.run([str(t / "h")], capture_output=True, text=True).stdout.splitlines()
                check("no Wow6432Node: probe 63 before and after, the 32-bit view is the plain key (pid 42 there), no second tree is made, the values stay",
                      out[0].startswith("A-nonode|pre=63 bits=29 post=63 again=29|p32=42 u32=7 made32=0|after pid32=42 user32=7 plain=42"), out)
                check("Wow6432Node without a Valve tree (state C): probe 0 before, 63 after, the 32-bit tree gets pid 42 and ActiveUser 7 and the restore takes them out",
                      out[1].startswith("B-node|pre=0 bits=31 post=63 again=29|p32=42 u32=7 made32=1|after pid32=3735928559 user32=3735928559 plain=42"), out)
                check("a stale 32-bit tree (a dead client's pid): probe 7 before, 63 after, the stale values come back at the end",
                      out[2].startswith("C-stale|pre=7 bits=31 post=63 again=29|p32=42 u32=7 made32=1|after pid32=260 user32=0 plain=42"), out)
        else:
            print("skip the host build: no C compiler")

print("PASS: Dock steam views" if ok else "FAILED: Dock steam views")
sys.exit(0 if ok else 1)
