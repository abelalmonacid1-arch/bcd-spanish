#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
"""A thread that waits for FEX's allocator lock sleeps, and the lock still excludes and recurses.

Compiles the lock of both FEX modules' rpmalloc.c (build/src/fex-*/External/rpmalloc) for the Mac, whose kernel has the
same __ulock_wait and __ulock_wake: contended increments are exact, and threads that wait half a second for a holder use
almost no CPU time.
"""
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if sys.platform != "darwin" or platform.machine() != "arm64":
    print("SKIP: needs an arm64 Mac")
    sys.exit(0)

HARNESS = r'''
#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/resource.h>
#include <unistd.h>
static inline uintptr_t get_thread_id(void) { return (uintptr_t)pthread_self(); }
static inline void wait_spin(void) { __asm__ volatile("yield" ::: "memory"); }
@CODE@
enum { THREADS = 12, ROUNDS = 40000 };
static unsigned long counter;
static void *contend(void *arg)
{
    for (int i = 0; i < ROUNDS; i++) {
        fex_ios_rpm_lock(); fex_ios_rpm_lock();
        counter++;
        fex_ios_rpm_unlock(); fex_ios_rpm_unlock();
    }
    return arg;
}
static void *once(void *arg) { fex_ios_rpm_lock(); counter++; fex_ios_rpm_unlock(); return arg; }
static double cpu(void)
{
    struct rusage u;
    getrusage(RUSAGE_SELF, &u);
    return u.ru_utime.tv_sec + u.ru_stime.tv_sec + (u.ru_utime.tv_usec + u.ru_stime.tv_usec) / 1e6;
}
int main(void)
{
    pthread_t t[THREADS];
    uint64_t sleeps, wakes;
    for (int i = 0; i < THREADS; i++) pthread_create(&t[i], 0, contend, 0);
    for (int i = 0; i < THREADS; i++) pthread_join(t[i], 0);
    assert(counter == (unsigned long)THREADS * ROUNDS);

    fex_ios_rpm_lock();
    double before = cpu();
    for (int i = 0; i < THREADS; i++) pthread_create(&t[i], 0, once, 0);
    usleep(500000);
    double used = cpu() - before;
    assert(counter == (unsigned long)THREADS * ROUNDS);
    fex_ios_rpm_unlock();
    for (int i = 0; i < THREADS; i++) pthread_join(t[i], 0);
    assert(counter == (unsigned long)THREADS * ROUNDS + THREADS);
    fex_ios_rpm_lock_stats(&sleeps, &wakes);
    assert(sleeps && wakes);
    printf("%d waiters for 0.5 s used %.3f s of CPU\n", THREADS, used);
    assert(used < 0.25);
    return 0;
}
'''
for name in ("fex-xtajit64", "fex-xtajit-wow64"):
    source = (ROOT / "build/src" / name / "External/rpmalloc/rpmalloc/rpmalloc.c").read_text()
    start = source.index("static _Atomic(uintptr_t) fex_ios_rpm_owner;")
    end = source.index("\n}\n", source.index("void fex_ios_rpm_lock_stats(")) + 3
    with tempfile.TemporaryDirectory() as directory:
        c, exe = Path(directory, "t.c"), Path(directory, "t")
        c.write_text(HARNESS.replace("@CODE@", source[start:end]))
        subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", str(c), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True, timeout=60)
    print(f"PASS: {name}: exclusive, recursive, and waiters sleep")
