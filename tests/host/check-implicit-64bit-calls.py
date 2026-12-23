#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A function that returns 64 bits must be declared where the unix side calls it.

build/ntdll-unix/build.sh compiles with -Wno-implicit-function-declaration (Wine's own files and the iPhone SDK need it), so a call to a
function no header declared compiles as a call that returns int: on arm64 the compiler keeps the low 32 bits and sign-extends them
(`bl _mach_absolute_time; sxtw x0, w0`). For the Mach calls that return kern_return_t that is the right answer. For mach_absolute_time
it is not: build/ntdll-unix/signal_arm64_ios.c called it without a declaration (engine review 2026-11-17), so the Mach exception thread's
tick counts were the low 32 bits, sign-extended. Bit 31 of the count flips every 89.5 s at the 24 MHz timebase: every 89.5 s one
[fault-cost] sample was dropped as implausible and the [perf-hint] rate (three reports in a row at 20,000 emulated stores a second) saw
the time jump and started counting again.
"""
from pathlib import Path
import os
import re
import subprocess
import sys

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n       " + detail) if detail and not cond else ""))
    ok = ok and bool(cond)


# Called without a declaration today; each returns int (kern_return_t, NTSTATUS, Boolean) or nothing, or its result is not used.
ALLOWED = {
    "mach_vm_region_recurse", "mach_vm_deallocate", "mach_vm_map", "mach_vm_allocate", "mach_vm_remap", "mach_vm_purgable_control",
    "mach_vm_read_overwrite", "bootstrap_look_up",                      # kern_return_t
    "sys_icache_invalidate", "unix_init_startup_info",                  # void
    "ios_tail_carve_lookup_trylock",                                    # int (virtual_ios.c)
    "NtWaitForSingleObject", "NtClose",                                 # NTSTATUS
    "MPTaskIsPreemptive", "MPCurrentTaskID", "CFNotificationCenterGetDistributedCenter",   # Wine's own main-thread code; results unused
}
FILES = ["virtual_ios.c", "signal_arm64_ios.c", "thread_ios.c", "server_ios.c", "loader_ios.c", "process_ios.c", "env_ios.c",
         "audio_null_ios.c"]

# ------------------------------------------------------------------ every undeclared call of the unix side is a known int/void one
require = "--require-wine" in sys.argv
wine = None
for cand in (os.environ.get("WINE_SRC"), str(R / "wine"), str(Path.home() / "madeira-bcd/wine")):
    if cand and (Path(cand) / "build-macos/include/config.h").exists():
        wine = Path(cand)
        break
sdk = subprocess.run(["xcrun", "--sdk", "iphoneos", "--show-sdk-path"], capture_output=True, text=True)
if not wine or sdk.returncode:
    if require:
        check("a configured Wine tree (WINE_SRC with build-macos/include/config.h) and the iPhone SDK are there (--require-wine)", False)
    else:
        print("SKIP the compile: no configured Wine tree or no iPhone SDK (the workflow runs it with --require-wine)")
else:
    b = R / "build/ntdll-unix"
    wb = wine / "build-macos"
    base = ["xcrun", "-sdk", "iphoneos", "clang", "-arch", "arm64", "-isysroot", sdk.stdout.strip(), "-miphoneos-version-min=17.0",
            "-O2", "-fPIC", "-fvisibility=hidden", "-fno-stack-protector", "-fno-strict-aliasing",
            "-Wno-int-conversion", "-Wimplicit-function-declaration", "-Wno-error=implicit-function-declaration",
            "-include", str(wb / "include/config.h"), "-include", str(b / "shims/wine_ios_exit.h"),
            "-I" + str(b / "shims"), "-I" + str(R / "build/madsync"), "-DHAVE_LINUX_NTSYNC_H=1",
            "-I" + str(wb / "dlls/ntdll"), "-I" + str(wine / "dlls/ntdll"), "-I" + str(wine / "dlls/ntdll/unix"),
            "-I" + str(wb / "include"), "-I" + str(wine / "include"),
            "-D__WINESRC__", "-DLTC_NO_PROTOTYPES", "-DLTC_SOURCE", "-D_NTSYSTEM_", "-D_ACRTIMP=", "-DWINBASEAPI=",
            '-DBINDIR="/usr/local/bin"', '-DLIBDIR="/usr/local/lib"', '-DDATADIR="/usr/local/share"', '-DSYSTEMDLLPATH=""',
            "-DWINE_UNIX_LIB", "-DWINE_IOS=1", "-Dget_thread_context=ntdll_get_thread_context",
            "-Dset_thread_context=ntdll_set_thread_context", "-fsyntax-only"]
    seen = set()
    for name in FILES:
        r = subprocess.run(base + [str(b / name)], capture_output=True, text=True)
        errors = [l for l in r.stderr.splitlines() if " error: " in l]
        undeclared = set(re.findall(r"call to undeclared function '([A-Za-z0-9_]+)'", r.stderr))
        seen |= undeclared
        new = sorted(undeclared - ALLOWED)
        check(f"{name}: compiles, and calls nothing undeclared beyond the known int/void functions", not errors and not new,
              "; ".join(errors[:2]) or "undeclared: " + ", ".join(new))
    check("mach_absolute_time is declared wherever the unix side calls it", "mach_absolute_time" not in seen)

print("PASS: implicit 64-bit calls" if ok else "FAILED: implicit 64-bit calls")
sys.exit(0 if ok else 1)
