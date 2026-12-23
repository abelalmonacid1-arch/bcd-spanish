#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_OPTIN_DLLS = combase: a thread with no COM state uses an MTA created on first need; no Wine runs (round 2026-11-11, G7 S1).

Unreal Engine 5's FAsyncLoadingThread creates the audio device enumerator on a thread that never started COM; no thread of the process had
made an MTA, Wine's combase answered CO_E_NOTINITIALIZED, the game did not check and called through NULL (Meccha Chameleon F4WD9B, Hubert
2CGJ07). The wine-pe-combase-implicit-mta worktree (build/pins.txt) changes apartment_get_current_or_mta() only; the changed combase ships
as combase-optin.dll next to the shipped combase.dll and a game gets it with env.MADEIRA_OPTIN_DLLS = combase.
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]

ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if detail and not cond else ""))
    ok = ok and bool(cond)


wine = Path(subprocess.run([str(root / "tools/src.sh"), "wine-pe-combase-implicit-mta"], check=True,
                           capture_output=True, text=True).stdout.strip())
src = wine / "dlls/combase/apartment.c"
patched = None

# 1. the committed file
if src.exists():
    patched = src.read_text()
else:
    check("the wine-pe-combase-implicit-mta worktree has dlls/combase/apartment.c", False, str(src))

# 2. the changed function on the host, with stubs for the apartment table
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if patched and cc:
    start = patched.index("static const char madeira_implicit_mta_tag")
    end = patched.index("\n}\n", patched.index("struct apartment * apartment_get_current_or_mta(void)")) + 3
    func = patched[start:end]
    harness = r'''
#include <stdio.h>
#include <string.h>
#include <stdint.h>
typedef long LONG; typedef unsigned long DWORD; typedef long HRESULT; typedef void *CO_MTA_USAGE_COOKIE;
#define FAILED(hr) ((hr) < 0)
#define S_OK 0
#define E_OUTOFMEMORY ((HRESULT)0x8007000eL)
struct apartment { int refs; };
static struct apartment g_mta_store, g_thread_apt_store;
static struct apartment *g_mta, *g_thread_apt;
static int increments, addrefs, errs, fail_alloc;
static struct apartment *com_get_current_apt(void) { return g_thread_apt; }
static void apartment_addref(struct apartment *a) { a->refs++; addrefs++; }
static struct apartment *apartment_get_mta(void) { if (g_mta) g_mta->refs++; return g_mta; }
static HRESULT apartment_increment_mta_usage(CO_MTA_USAGE_COOKIE *c)
{
    *c = NULL;
    if (fail_alloc) return E_OUTOFMEMORY;
    increments++;
    if (!g_mta) { g_mta = &g_mta_store; g_mta->refs = 1; }
    else g_mta->refs++;
    return S_OK;
}
static LONG InterlockedExchange(LONG volatile *p, LONG v) { LONG o = *p; *p = v; return o; }
static DWORD GetCurrentThreadId(void) { return 0x164; }
#define ERR(...) do { errs++; if (getenv("SHOW")) printf(__VA_ARGS__); } while (0)
#include <stdlib.h>
''' + func + r'''
#define EXPECT(c, what) do { if (!(c)) { printf("FAIL %s\n", what); bad++; } } while (0)
int main(void)
{
    int bad = 0;
    struct apartment *a;
    /* a thread with an apartment of its own */
    g_thread_apt = &g_thread_apt_store;
    a = apartment_get_current_or_mta();
    EXPECT(a == &g_thread_apt_store && increments == 0 && g_mta == NULL, "a thread with an apartment gets it and no MTA is made");
    g_thread_apt = NULL;
    /* no apartment, an MTA exists */
    g_mta = &g_mta_store; g_mta->refs = 1;
    a = apartment_get_current_or_mta();
    EXPECT(a == g_mta && increments == 0 && errs == 0, "a thread without an apartment gets the existing MTA, no second usage, no log line");
    g_mta = NULL;
    /* allocation failure: nothing is made */
    fail_alloc = 1;
    a = apartment_get_current_or_mta();
    EXPECT(a == NULL && g_mta == NULL, "an allocation failure still gives NULL, as before");
    fail_alloc = 0;
    /* neither: the MTA is created once */
    a = apartment_get_current_or_mta();
    EXPECT(a == &g_mta_store && increments == 1 && errs == 1, "with neither, the MTA is created (one usage) and said once");
    a = apartment_get_current_or_mta();
    EXPECT(a == &g_mta_store && increments == 1 && errs == 1, "every later call finds it: no second usage, no second line");
    printf(bad ? "FAILED\n" : "OK\n");
    return bad != 0;
}
'''
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "t.c").write_text(harness)
        b = subprocess.run([cc, "-w", "-o", str(Path(tmp) / "t"), str(Path(tmp) / "t.c")], capture_output=True, text=True)
        check("the changed function compiles on the host", b.returncode == 0, b.stderr)
        if b.returncode == 0:
            r = subprocess.run([str(Path(tmp) / "t")], capture_output=True, text=True)
            check("a thread with an apartment, with an MTA, with neither and with a failing allocation behave as designed",
                  r.returncode == 0 and r.stdout.strip() == "OK", r.stdout + r.stderr)
else:
    print("skip the host run: no committed file or no C compiler")

print("PASS: combase implicit MTA" if ok else "FAILED: combase implicit MTA")
sys.exit(0 if ok else 1)
