#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_PAUSE_IN_BACKGROUND = 1 (opt-in): Metal work waits while the app is not active.

iOS refuses GPU work from the background; what a game submitted in the seconds after Home was
lost (gameplay.md section 2.2 of the iOS 18 audit). winemetal's commit and present
(dxmt/src/winemetal/unix/winemetal_unix.c) call madeira_app_wait_active (WineProcessBridge.m) first.
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
bridge = (root / "app/Madeira/WineProcessBridge.m").read_text()
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


code = bridge[bridge.index("static pthread_mutex_t g_madeira_active_lock"):bridge.index("/* Activate the session and ask the driver")]
harness = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <unistd.h>
#include <pthread.h>
#include <stdatomic.h>
#include <sys/time.h>
""" + code + r"""
static void *worker(void *arg) { *(int *)arg = madeira_app_wait_active("commit"); return NULL; }
static void *waker(void *arg) { (void)arg; usleep(200000); madeira_set_inactive(0); return NULL; }
int main(void)
{
    pthread_t w, k;
    int r = -1;
    struct timeval a, b;
    if (madeira_app_wait_active("commit") != 0) { puts("FAIL active: no wait"); return 1; }
    madeira_set_inactive(1);
    if (madeira_app_wait_active("present") != 0) { puts("FAIL the main thread never waits"); return 1; }
    gettimeofday(&a, NULL);
    pthread_create(&w, NULL, worker, &r); pthread_create(&k, NULL, waker, NULL);
    pthread_join(w, NULL); pthread_join(k, NULL);
    gettimeofday(&b, NULL);
    if (r != 1 || (b.tv_sec - a.tv_sec) + (b.tv_usec - a.tv_usec) / 1e6 < 0.15) { puts("FAIL a worker waits until active"); return 1; }
    r = -1; pthread_create(&w, NULL, worker, &r); pthread_join(w, NULL);
    if (r != 0) { puts("FAIL active again: no wait"); return 1; }
    puts("ok");
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang")
if sys.platform != "darwin" or not cc:
    print("SKIP: the wait uses pthread_main_np (macOS CI runs it)")
else:
    with tempfile.TemporaryDirectory() as t:
        c = Path(t) / "wait.c"
        c.write_text(harness)
        exe = Path(t) / "wait"
        b = subprocess.run([cc, "-std=c11", "-Wall", "-o", str(exe), str(c)], capture_output=True, text=True)
        check("the bridge's wait compiles on its own", b.returncode == 0)
        if b.returncode:
            print(b.stderr[-2000:])
        else:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            if r.returncode:
                print(r.stdout[-2000:])
            check("active: no wait; main thread: no wait; a worker waits until active, then goes on",
                  r.returncode == 0 and r.stdout.strip().endswith("ok"))

print("PASS: pause while inactive" if ok else "FAILED: pause while inactive")
sys.exit(0 if ok else 1)
