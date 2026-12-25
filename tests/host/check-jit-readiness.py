#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""JIT readiness and the trap fallback (ios18-jit, 2026-10-18; docs/research/ios18-2026-10-18/runtime.md §2.3-2.5).

Swift (swiftc; --require-swift makes its absence a failure): the pure decisions, compiled from the
app's own source: readiness and the attach-and-leave poll.

C (cc): JITAllocator.c's own functions, compiled for this Mac and run: the trap handler's install
rule; on an arm64 Mac, BRK #0xf00d with the handler returns 0.
"""
from pathlib import Path
import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
app = root / "app/Madeira"
stik = (app / "StikJITHelper.swift").read_text()
alloc = (app / "JITAllocator.c").read_text()

ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
ok = True


def check(label, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + label + (("\n     " + detail) if detail and not cond else ""))
    ok = ok and bool(cond)


def braced(text, signature):
    """`signature` up to its matching closing brace."""
    start = text.index(signature)
    i = text.index("{", start)
    depth = 0
    while True:
        depth += (text[i] == "{") - (text[i] == "}")
        i += 1
        if depth == 0:
            return text[start:i]


def c_function(text, signature):
    start = text.index(signature)
    return text[start:text.index("\n}", start) + 2] + "\n"


install = c_function(alloc, "void jit_install_trap_handler(bool when_debugged)")

# ---- Swift: the pure decisions ------------------------------------------------------
pure = "\n".join(braced(stik, sig) for sig in (
    "static func readiness(", "static func attachPoll("))
attach_enum = stik[stik.index("enum AttachPoll: Equatable"):]
attach_enum = attach_enum[:attach_enum.index("\n")] + "\n"
swift_test = r'''
import Foundation
enum StikJITHelper {
''' + attach_enum + pure + r'''
}
var failed = 0
var passed = 0
func expect(_ c: Bool, _ what: String) { if !c { failed += 1; print("FAIL " + what) } else { passed += 1; print("ok   " + what) } }
// Readiness with CS_DEBUGGED set.
let R = StikJITHelper.readiness
expect(R(true, false, true), "a debugger attached (the everyday path): ready")
expect(!R(true, false, false), "attached and left (StikDebug's app list): not ready")
expect(R(true, true, false), "after the early detach, this run's pool: still ready (b0ab3a3's case)")
expect(R(false, false, false), "MADEIRA_JIT_ATTACH_CHECK=0: CS_DEBUGGED alone, as before")
// One poll of Enable JIT's wait.
let A = StikJITHelper.attachPoll
expect(A(true, false, true, true, true) == .ready, "ready wins")
expect(A(false, false, true, false, false) == .attachedAndLeft, "CS_DEBUGGED appeared in this wait, nothing traced: left")
expect(A(false, true, true, false, false) == .waiting, "CS_DEBUGGED from before the wait, no attach seen: still waiting")
expect(A(false, true, true, false, true) == .attachedAndLeft, "an attach seen in this wait, nothing traced now: left")
expect(A(false, false, false, false, false) == .waiting, "nothing yet: waiting")
expect(A(false, false, true, true, true) == .waiting, "traced without being ready: waiting")
print("swift: \(passed) passed, \(failed) failed")
exit(failed == 0 ? 0 : 1)
'''

swiftc = shutil.which("swiftc") or ""
with tempfile.TemporaryDirectory(prefix="bcd-jit-readiness-") as tmpdir:
    tmp = Path(tmpdir)
    if swiftc:
        src = tmp / "main.swift"
        src.write_text(swift_test)
        exe = tmp / "swift-check"
        b = subprocess.run([swiftc, "-swift-version", "5", "-o", str(exe), str(src)], capture_output=True, text=True)
        check("the decisions compile from StikJITHelper.swift's own source", b.returncode == 0, b.stderr[-3000:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            fails = [l for l in r.stdout.splitlines() if l.startswith("FAIL")]
            summary = (r.stdout.strip().splitlines() or ["no output"])[-1]
            check("the decision tables: " + summary, r.returncode == 0 and not fails,
                  "\n     ".join(fails) + r.stderr[-1000:])
    elif args.require_swift:
        check("Swift compiler available", False)
    else:
        print("SKIP: no Swift compiler; CI runs this check with --require-swift")

    # ---- C: JITAllocator.c's own functions on this Mac ------------------------------
    cc = os.environ.get("CC", "cc")
    if sys.platform != "darwin":
        print("SKIP: the C part needs Mach (macOS)")
    else:
        # The handler reads arm64 registers: on an Intel Mac a stand-in with its name, for the install rule.
        trap = c_function(alloc, "static void sigtrap_handler(") if platform.machine() == "arm64" else \
            "static void sigtrap_handler(int sig, siginfo_t *info, void *context) { (void)sig; (void)info; (void)context; }\n"
        harness = r'''
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static void jit_log(const char *fmt, ...) { va_list a; va_start(a, fmt); fputs("     log: ", stdout); vfprintf(stdout, fmt, a); va_end(a); fputc('\n', stdout); }
static bool g_debugged;
static bool jit_check_debugged(void) { return g_debugged; }
''' + trap + install + r'''
static int failed;
#define EXPECT(c, ...) do { if (c) { printf("ok   "); } else { printf("FAIL "); failed++; } printf(__VA_ARGS__); printf("\n"); } while (0)
int main(void)
{
    struct sigaction now;
    setvbuf(stdout, NULL, _IONBF, 0);

    /* the trap handler's install rule */
    struct sigaction dfl; memset(&dfl, 0, sizeof dfl); dfl.sa_handler = SIG_DFL; sigaction(SIGTRAP, &dfl, NULL);
    g_debugged = true; jit_install_trap_handler(false); sigaction(SIGTRAP, NULL, &now);
    EXPECT(now.sa_handler == SIG_DFL, "CS_DEBUGGED with MADEIRA_JIT_TRAP_FALLBACK=0: no handler, as before");
    jit_install_trap_handler(true); sigaction(SIGTRAP, NULL, &now);
    EXPECT((now.sa_flags & SA_SIGINFO) && now.sa_sigaction == sigtrap_handler, "CS_DEBUGGED: the handler goes in");
    sigaction(SIGTRAP, &dfl, NULL); g_debugged = false; jit_install_trap_handler(false); sigaction(SIGTRAP, NULL, &now);
    EXPECT(now.sa_sigaction == sigtrap_handler, "no CS_DEBUGGED: the handler goes in, as before");
#if defined(__aarch64__)
    {   /* the pool request's BRK with nobody attached: x0 = 0, the process goes on */
        register uint64_t x0 __asm__("x0") = 0x1234;
        register uint64_t x1 __asm__("x1") = 0x4000;
        __asm__ volatile("mov x16, #1\n brk #0xf00d\n" : "+r"(x0) : "r"(x1) : "x16", "memory");
        EXPECT(x0 == 0, "BRK #0xf00d with the handler: returns 0 (got %llu)", (unsigned long long)x0);
    }
#endif
    return failed ? 1 : 0;
}
'''
        src = tmp / "trap.c"
        src.write_text(harness)
        exe = tmp / "trap"
        b = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-g", str(src), "-o", str(exe)], capture_output=True, text=True)
        check("JITAllocator.c's trap functions compile for this Mac (-Wall -Werror)",
              b.returncode == 0, b.stderr[-3000:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=120)
            print("\n".join("     " + l for l in r.stdout.splitlines() if l.startswith(("ok", "FAIL"))))
            check("they behave on this Mac",
                  r.returncode == 0 and "FAIL" not in r.stdout, r.stdout[-2500:] + r.stderr[-800:])

print("check-jit-readiness: PASS" if ok else "check-jit-readiness: FAILED")
sys.exit(0 if ok else 1)
