#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A game that never asks for a controller (a game's own line `pad-auto = 1`; app/Madeira/BCDPadAuto.swift, BCDPadAutoLive.swift,
Winios/WiniosGamepad.c). No iPhone, no controller.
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


# ---- 1. the rules
if not shutil.which("xcrun"):
    check("xcrun swiftc is here for the Swift part", "--require-swift" not in sys.argv)
else:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        shutil.copy(R / "tests/host/bcd_pad_auto_checks.swift", t / "main.swift")
        r = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(t / "run"), str(t / "main.swift"), str(APP / "BCDPadAuto.swift")], capture_output=True, text=True)
        if check("BCDPadAuto.swift and its harness compile on the host", r.returncode == 0):
            r = subprocess.run([str(t / "run")], capture_output=True, text=True)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL"):
                    print(line)
            check(f"the Swift harness: {sum(1 for l in r.stdout.splitlines() if l.startswith('PASS'))} checks, none failing", r.returncode == 0 and "ALL PASS" in r.stdout)
        else:
            print((r.stdout + r.stderr)[-2500:])

# ---- 2. the engine's count
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    print("SKIP: no C compiler for the counter")
else:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "main.c").write_text(r'''
#include "WiniosGamepad.h"
#include <stdio.h>
#include <string.h>
static int fails;
static void expect(int c, const char *m) { printf("%s %s\n", c ? "ok  " : "FAIL", m); if (!c) fails++; }
int main(void) {
  struct winios_gamepad pad, out;
  struct winios_hidpad hid;
  int i;
  expect(winios_gamepad_read_count() == 0, "nothing read yet: 0");
  memset(&pad, 0, sizeof pad); pad.connected = 1; pad.buttons = 0x1000;
  winios_gamepad_set_state(0, &pad);
  winios_hidpad_get_state(&hid);
  winios_gamepad_set_vibration(0, 1, 2);
  expect(winios_gamepad_read_count() == 0, "publishing a pad, the HID pad and vibration are not reads");
  expect(winios_gamepad_get_state(0, &out) == 1 && out.buttons == 0x1000 && winios_gamepad_read_count() == 1, "one read of a connected slot: 1, and the answer is what it was");
  for (i = 1; i < 4; i++) winios_gamepad_get_state(i, &out);
  expect(winios_gamepad_read_count() == 4, "reads of the three empty slots count too (a game asks even with no controller)");
  winios_gamepad_get_state(-1, &out); winios_gamepad_get_state(4, &out);
  expect(winios_gamepad_read_count() == 4, "a slot that does not exist is not counted (and not read)");
  for (i = 0; i < 1000; i++) winios_gamepad_get_state(i & 3, NULL);
  expect(winios_gamepad_read_count() == 1004, "a thousand more: 1004");
  return fails ? 1 : 0;
}
''')
        b = subprocess.run([cc, "-std=gnu11", "-O1", "-Wall", "-Wextra", f"-I{APP / 'Winios'}", "-o", str(t / "h"), str(t / "main.c"), str(APP / "Winios/WiniosGamepad.c"), "-lpthread"],
                           capture_output=True, text=True)
        if check("WiniosGamepad.c compiles on the host without a warning", b.returncode == 0 and "warning" not in b.stderr):
            r = subprocess.run([str(t / "h")], capture_output=True, text=True, timeout=60)
            print(r.stdout.rstrip())
            check("the count of XInput reads", r.returncode == 0 and "ok  " in r.stdout)
        else:
            print(b.stderr[-2000:])

print("FAILED: pad auto" if failures else "PASS: pad auto")
sys.exit(1 if failures else 0)
