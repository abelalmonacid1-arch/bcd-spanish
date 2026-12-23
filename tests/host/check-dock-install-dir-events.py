#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Madeira Dock: the two silent install-folder failures (host result 41) report which check failed (round 630, agent A1 S16).

N14Q6D (GP Bikes, build 626, a first start): no byte came from Steam's servers, the offline fallback ran and the start ended with a
silent 41. The host says which check failed.
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True
LEN_DECL = "    DWORD length = GetEnvironmentVariableW(L\"MADEIRA_STEAM_HOST_EXPECTED_INSTALL\", expected, 32768);\n"


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


dock = root / "madeira-dock"
src = (dock / "src/launch.c").read_text()
with tempfile.TemporaryDirectory(prefix="madeira-dock-install-dir-") as td:
    t = Path(td)
    cut = src[src.index(LEN_DECL):]
    cut = cut[:cut.index("    length = GetFullPathNameW(actual, 32768, normalized, NULL);\n")]
    harness = r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
typedef unsigned int DWORD;
#define CP_UTF8 65001
#define MB_ERR_INVALID_CHARS 8
#define L_EXPECT L"MADEIRA_STEAM_HOST_EXPECTED_INSTALL"
struct obs { void (*event)(const char *, int32_t); };
static char events[256];
static void ev(const char *name, int32_t v) { char b[96]; snprintf(b, sizeof b, "%s=%d ", name, v); strncat(events, b, sizeof events - strlen(events) - 1); }
static DWORD env_length;              /* what GetEnvironmentVariableW returns */
static int32_t client_got; static const char *client_text; static int utf8_ok;
static DWORD GetEnvironmentVariableW(const wchar_t *n, wchar_t *v, DWORD size) { (void)n; if (size) v[0] = 0; return env_length; }
typedef int32_t (*install_dir_fn)(void *, uint32_t, char *, int32_t);
static int32_t fake_install_dir(void *m, uint32_t a, char *out, int32_t size)
{ (void)m; (void)a; memset(out, 'x', (size_t)size); if (client_text) memcpy(out, client_text, strlen(client_text) + 1); return client_got; }
static int MultiByteToWideChar(unsigned cp, unsigned flags, const char *s, int n, wchar_t *out, int size)
{ (void)cp; (void)flags; (void)s; (void)n; (void)out; (void)size; return utf8_ok; }
static int run(void)
{
    struct obs obs = { ev }, *o = &obs;
    static void *vtable[6] = { 0, 0, 0, 0, 0, (void *)fake_install_dir };
    void *manager_obj = vtable, *manager = &manager_obj;
    uint32_t appid = 1;
    static char actual_utf8[32768];
    static wchar_t actual[32768], expected[32768];
    events[0] = 0;
''' + cut + r'''
    (void)got; (void)expected;
    return 0;
}
int main(void)
{
    struct { DWORD len; int32_t got; const char *text; int utf8; } c[] = {
        {0, 10, "c:\\games", 1}, {32768, 10, "c:\\games", 1}, {9, 0, "", 1}, {9, -1, NULL, 1}, {9, 32768, "c:\\games", 1},
        {9, 10, NULL, 1}, {9, 10, "c:\\games", 0}, {9, 10, "c:\\games", 1},
    };
    for (unsigned i = 0; i < sizeof c / sizeof c[0]; i++) {
        env_length = c[i].len; client_got = c[i].got; client_text = c[i].text; utf8_ok = c[i].utf8;
        printf("%d|%s\n", run(), events);
    }
    return 0;
}
'''
    cc = shutil.which("cc") or shutil.which("clang")
    if cc:
        (t / "h.c").write_text(harness)
        b = subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-variable", "-Wno-unused-function",
                            str(t / "h.c"), "-o", str(t / "h")], capture_output=True, text=True)
        check("the checks build on the host (C11, warnings are errors)", b.returncode == 0, b.stderr[-1500:])
        if b.returncode == 0:
            out = subprocess.run([str(t / "h")], capture_output=True, text=True).stdout.splitlines()
            check("an unset or too long recorded folder: its length and 41",
                  out[:2] == ["41|launch-install-directory-expected-length=0 ", "41|launch-install-directory-expected-length=32768 "], out)
            check("an empty, failed, too long, unterminated or non-UTF-8 answer: the client's value and 41",
                  out[2:7] == ["41|launch-install-directory-got=0 ", "41|launch-install-directory-got=-1 ",
                               "41|launch-install-directory-got=32768 ", "41|launch-install-directory-got=10 ",
                               "41|launch-install-directory-got=10 "], out)
            check("a good answer reports nothing and goes on", out[7] == "0|", out)
    else:
        print("skip the host build: no C compiler")

print("PASS: Dock install-folder events" if ok else "FAILED: Dock install-folder events")
sys.exit(0 if ok else 1)
