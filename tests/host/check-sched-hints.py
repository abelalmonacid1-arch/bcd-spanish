#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Scheduler hints for a running game, and the watch on the fast cores' clock (bcd.cfg `sched-hints`; app/Madeira/BCDSchedHints.swift,
BCDSchedHints.m). No iPhone.
"""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
failures = []


def check(what, cond):
    print(("PASS: " if cond else "FAIL: ") + what)
    if not cond:
        failures.append(what)
    return cond


# ---- 1. the kernel helpers, run here
cc = shutil.which("cc") or shutil.which("clang")
if sys.platform != "darwin" or not cc:
    print("SKIP: the kernel helpers are run on a Mac only")
else:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "main.c").write_text(r'''
#include <mach/mach.h>
#include <mach/task_policy.h>
#include <stdio.h>
#include <unistd.h>
int madeira_sched_task_tiers(unsigned *latency, unsigned *throughput);
void madeira_sched_task_qos(unsigned latency, unsigned throughput, int *kr_latency, int *kr_throughput);
unsigned madeira_sched_first_latency_tier(void);
unsigned madeira_sched_first_throughput_tier(void);
int madeira_cpu_clock_sample(double *fast_ms, double *fast_cycles, double *wall_ms);
static int fails;
static void expect(int c, const char *m) { printf("%s %s\n", c ? "ok  " : "FAIL", m); if (!c) fails++; }
int main(void) {
  unsigned l = 9, t = 9, l0, t0;
  int a = -1, b = -1, one = (int)LATENCY_QOS_TIER_0;
  double f1 = -1, c1 = -1, w1 = -1, f2 = -1, c2 = -1, w2 = -1;
  volatile double burn = 0;
  expect(madeira_sched_task_tiers(&l0, &t0) == 0, "the process's tiers can be read");
  expect(madeira_sched_first_latency_tier() == 0xff0001 && madeira_sched_first_throughput_tier() == 0xfe0001, "the first tiers are the SDK's LATENCY_QOS_TIER_0 and THROUGHPUT_QOS_TIER_0");
  expect(task_policy_set(mach_task_self(), TASK_BASE_LATENCY_QOS_POLICY, (task_policy_t)&one, 1) == KERN_INVALID_ARGUMENT,
         "one number with a count of 1 (as Porthole passes it) is refused by the kernel: KERN_INVALID_ARGUMENT");
  expect(madeira_sched_task_tiers(&l, &t) == 0 && l == l0 && t == t0, "and it changed nothing");
  madeira_sched_task_qos(madeira_sched_first_latency_tier(), madeira_sched_first_throughput_tier(), &a, &b);
  expect(a == 0 && b == 0, "the two-field structure is taken for both tiers");
  expect(madeira_sched_task_tiers(&l, &t) == 0 && l == 0xff0001 && t == 0xfe0001, "read back: the process has the first latency and throughput tiers");
  madeira_sched_task_qos(l0, t0, &a, &b);
  expect(a == 0 && b == 0 && madeira_sched_task_tiers(&l, &t) == 0 && l == l0 && t == t0, "put back: the process has what it started with");
  expect(madeira_cpu_clock_sample(&f1, &c1, &w1) == 0 && f1 >= 0 && c1 >= 0 && w1 > 0, "the counters read");
  for (int i = 0; i < 20000000; i++) burn += i * 0.5;
  usleep(20000);
  expect(madeira_cpu_clock_sample(&f2, &c2, &w2) == 0 && w2 - w1 >= 15 && w2 - w1 < 5000 && f2 >= f1 && c2 >= c1, "a second reading is later, in milliseconds, and never behind the first");
  return fails ? 1 : 0;
}
''')
        shutil.copy(APP / "BCDSchedHints.m", t / "helper.c")
        b = subprocess.run([cc, "-std=gnu11", "-O1", "-Wall", "-Wextra", "-o", str(t / "h"), str(t / "main.c"), str(t / "helper.c")], capture_output=True, text=True)
        if check("the kernel helpers compile on this Mac as plain C, without a warning", b.returncode == 0 and "warning" not in b.stderr):
            r = subprocess.run([str(t / "h")], capture_output=True, text=True, timeout=60)
            print(r.stdout.rstrip())
            check("the kernel helpers, run here", r.returncode == 0 and "ok  " in r.stdout)
        else:
            print(b.stderr[-2000:])

# ---- 2. the rule and the words
if not shutil.which("xcrun"):
    check("xcrun swiftc is here for the Swift part", "--require-swift" not in sys.argv)
else:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        shutil.copy(R / "tests/host/bcd_sched_hints_checks.swift", t / "main.swift")
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(t / "run"), str(t / "main.swift"), str(APP / "BCDSchedHints.swift")],
                           capture_output=True, text=True)
        if check("BCDSchedHints.swift and its harness compile on the host", r.returncode == 0):
            r = subprocess.run([str(t / "run")], capture_output=True, text=True)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL"):
                    print(line)
            check(f"the Swift harness: {sum(1 for l in r.stdout.splitlines() if l.startswith('PASS'))} checks, none failing",
                  r.returncode == 0 and "ALL PASS" in r.stdout)
        else:
            print((r.stdout + r.stderr)[-2500:])


print("FAILED: scheduler hints" if failures else "PASS: scheduler hints")
sys.exit(1 if failures else 0)
