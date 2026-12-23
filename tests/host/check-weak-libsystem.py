#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""0.1.682's launch crash on iOS 26 and older (2026-11-20): pipe2() from the iOS 27 SDK; 0.1.712's on an iOS 27.2 beta.

The crash reports (iPadOS 26.6.2, iPad Air M1, SideStore): SIGSEGV at address 0 in server_pipe <- init_thread_pipe <-
server_init_process <- __wine_main, on every game launch. Wine's configure, run against the iOS 27 SDK, defined HAVE_PIPE2; pipe2()
exists only from iOS 27, so the app imported it weakly and called NULL on older systems.
"""
import importlib.util
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + ("" if cond or not detail else "\n     " + str(detail)[:1500]))
    ok = ok and bool(cond)


spec = importlib.util.spec_from_file_location("cwl", R / "tools/check-weak-libsystem.py")
cwl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cwl)
fixture = """/x/Madeira [arm64]:
    -imports:
      0x0601  _pipe2 [weak-import] (from libSystem)
      0x0602  __availability_version_check [weak-import] (from libSystem)
      0x0603  _os_sync_wake_by_address_any [weak-import] (from libSystem)
      0x0604  _$s10Foundation4DateV2geoiySbAC_ACtFZ [weak-import] (from Foundation)
      0x0605  _OBJC_CLASS_$_UIHingeInteraction [weak-import] (from UIKit)
      0x0606  _pipe (from libSystem)
      0x0607  __ZNSt3__1newthing [weak-import] (from libc++)
            _pthread_mutexattr_init [weak-import] (from libSystem)
"""
got = cwl.weak_c_imports(fixture)
names = [s for s, _ in got]
check("the parser: weak C imports from libSystem and libc++ only, with or without an ordinal column",
      names == ["_pipe2", "__availability_version_check", "_os_sync_wake_by_address_any", "__ZNSt3__1newthing",
                "_pthread_mutexattr_init"], got)
check("the known list lets the compiler's check, os_sync and Mesa's pthread names through, not pipe2",
      [n for n in names if n not in cwl.KNOWN] == ["_pipe2", "__ZNSt3__1newthing"])

nm = """0000000100945300 t _$sScg4next9isolationxSgScA_pSgYi_tYaKFTwb
0000000100945400 t _$sScg4next9isolationxSgScA_pSgYi_tYaKFTwB
000000010097aea8 t _$s10Foundation4DateV2geoiySbAC_ACtFZTwb
0000000100001000 T _main
"""
th = cwl.backdeploy_thunks(nm)
check("the nm parser: Twb thunks only", th == ["_$sScg4next9isolationxSgScA_pSgYi_tYaKFTwb", "_$s10Foundation4DateV2geoiySbAC_ACtFZTwb"], th)
check("the known list lets ThrowingTaskGroup.next through, not Date >=",
      [n for n in th if n not in cwl.KNOWN_BACKDEPLOY] == ["_$s10Foundation4DateV2geoiySbAC_ACtFZTwb"])

print("PASS: weak C imports" if ok else "FAILED: weak C imports")
sys.exit(0 if ok else 1)
