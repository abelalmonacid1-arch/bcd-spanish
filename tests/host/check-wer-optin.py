#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""wer-optin.dll (env.MADEIRA_WER = 1): Wine's wer.dll for the one game that imports it; no Wine runs.

Hello Neighbor's Unreal Engine 4 program imports wer.dll, which BCD does not ship, so the game
ended at once with 0xc0000135 (a tester's Send Log, build 573). Shipping Wine's wer.dll for every
game was taken back (b960fe4a): it has 68 unimplemented exports, and a program that loads wer.dll
optionally today could be aborted by one of them. So it is opt-in, per game:

  - build/wine12 stages Wine's own arm64ec wer.dll (build/wine12/modules.tsv) as wer-optin.dll,
    stripped and padded like the other modules, and never as wer.dll;
  - app/Madeira/WineProcessBridge.m links it as wer.dll for a session whose game file has
    env.MADEIRA_WER = 1, removes a link of ours that an earlier session left when the line is
    gone (wer.dll is no part of the bundle, so the per-session farms never touch it), and the
    switch ends with the session;
  - the settings catalog documents the switch, and auto-tune's rule "wer-dll-optin" adds it after
    a "Library wer.dll ... not found" failure (tests/fixtures/autotune/hello-neighbor-*.log).

Checks: the staging, the bridge, the catalog, the rule, mk/checks.txt.
"""
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what)
    ok = ok and bool(cond)


# ---- the build: build/wine12 stages it ---------------------------------------
rows = [l.split('\t') for l in (root / 'build/wine12/modules.tsv').read_text().splitlines() if l.strip()]
ec = {name.lower(): target for arch, name, target in rows if arch == 'arm64ec'}
check('build/wine12/modules.tsv stages Wine\'s arm64ec wer.dll as wer-optin.dll',
      ec.get('wer-optin.dll') == 'dlls/wer/arm64ec-windows/wer.dll')
check('and never stages wer.dll in the 64-bit set', 'wer.dll' not in ec)
stage = (root / 'build/wine12/stage-single-engine-pe.py').read_text()
check('the staging strips and pads it like the other modules',
      "FINISH(str(source), str(dest), str(strip), arch != 'i386',\n                   0x50000 if name in ('ntdll.dll', 'ntdll-sync.dll', 'ntdll-xsec.dll') else 0x10000)" in stage)
sys.path.insert(0, str(root / 'build/wine12'))
import profiles
check('it is Wine\'s own wer (a module of the Wine 12 build, no profile variant)',
      not any(base.lower() == 'wer.dll' for variants in profiles.PROFILES.values() for _, base, _, _ in variants))

# ---- the app ----------------------------------------------------------------
bridge = (root / 'app/Madeira/WineProcessBridge.m').read_text()
blk = bridge[bridge.index('const char *werOptIn = getenv("MADEIRA_WER");'):]
blk = blk[:blk.index('\n            }\n')]
check('WineProcessBridge links it for MADEIRA_WER=1: sysx64 in any session, system32 too in an ARM64EC one',
      "if (werOptIn && werOptIn[0] == '1')" in blk and 'use_arm64ec && werOptIn' not in blk and
      'stringByAppendingPathComponent:@"wer-optin.dll"' in blk and
      '[prefix stringByAppendingPathComponent:@"drive_c/windows/sysx64"]];' in blk and
      'if (use_arm64ec) [werDirs addObject:sys32Dir];' in blk and
      'stringByAppendingPathComponent:@"wer.dll"' in blk and
      'createSymbolicLinkAtPath:dst withDestinationPath:werDll' in blk)
check('and says so either way',
      'MADEIRA_WER=1: wer.dll -> wer-optin.dll' in blk and 'MADEIRA_WER=1 but this build has no wer-optin.dll' in blk)
check('without the line it removes only a link of ours (to wer-optin.dll) from sysx64 and system32',
      'destinationOfSymbolicLinkAtPath:dst' in blk and '[to.lastPathComponent isEqualToString:@"wer-optin.dll"]' in blk and
      '@[ [prefix stringByAppendingPathComponent:@"drive_c/windows/sysx64"], sys32Dir ]' in blk and
      blk.count('removeItemAtPath:dst') == 2)
check('the switch ends with the session', 'unsetenv("MADEIRA_WER");' in bridge)

# ---- catalog, rule, fixture, checks ---------------------------------------------
gen = (root / 'build/tools/gen-config-catalog.py').read_text()
swift = (root / 'app/Madeira/ConfigCatalog.generated.swift').read_text()
check('the catalog documents env.MADEIRA_WER (off by default) and is generated with it',
      '"env.MADEIRA_WER": {' in gen and 'key: "env.MADEIRA_WER"' in swift and
      re.search(r'key: "env\.MADEIRA_WER"[^\n]*kind: \.bool, defaultValue: "0"', swift))
rules = (root / 'build/tools/autotune_rules.py').read_text()
rule = rules[rules.index('"id": "wer-dll-optin"'):]
rule = rule[:rule.index('\n    },\n')]
check('auto-tune adds the line after a "Library wer.dll ... not found" failure and not again once it ran',
      '"lines": ["env.MADEIRA_WER = 1"]' in rule and 'err:module:import_dll Library wer.dll' in rule and
      '"none": [s("MADEIRA_WER=1: wer.dll -> wer-optin.dll")]' in rule)
# (round 624 part 13 added two more Hello Neighbor fixtures, for the SHA extension: any of them may come first)
check('a fixture proves it', any('env.MADEIRA_WER = 1' in f.read_text() for f in root.glob('tests/fixtures/autotune/hello-neighbor-*.expect')))
wf = (root / 'build/obj/build-definition.txt').read_text()
check('mk/checks.txt runs this check', 'python3 tests/host/check-wer-optin.py' in wf)
check('no game list sets it ahead of a failure',
      'MADEIRA_WER' not in (root / 'app/Madeira/GameRecommendations.swift').read_text()
      if (root / 'app/Madeira/GameRecommendations.swift').exists() else True)

print('PASS: wer opt-in' if ok else 'FAILED: wer opt-in')
sys.exit(0 if ok else 1)
