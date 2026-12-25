#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The JIT rules of BCD's Settings, and the build of the preview app, on the host.

The rules part of app/Madeira/BCDJIT.swift is compiled on its own and run: per environment
it gives the methods that work there and the shortcut. tools/ui-preview.py --build-only then builds the preview app (app/BCDPreview);
--require-preview fails without xcrun.

Needs swiftc (xcrun's on macOS) for the rules. Synthetic data only: no Steam, no device.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
app = root / 'app/Madeira'
failures = 0


def require(condition, label):
    global failures
    print(('PASS: ' if condition else 'FAIL: ') + label)
    if not condition:
        failures += 1


# JIT: the rules, compiled and run.
jit_text = (app / 'BCDJIT.swift').read_text()
rules = jit_text[jit_text.index('// MARK: - Rules'):jit_text.index('// MARK: - End of rules')]
TEST = r'''
import Foundation
var failures = 0
func expect(_ ok: Bool, _ label: String) { print((ok ? "PASS: " : "FAIL: ") + label); if !ok { failures += 1 } }
func p(lc: Bool = false, sim: Bool = false) -> BCDJITPlatform {
    BCDJITPlatform(osMajor: 27, osMinor: 0, inLiveContainer: lc, simulator: sim)
}
let all: [BCDJITMethodChoice] = [.automatic, .stikDebug, .builtIn]
expect(BCDJITRules.offered(p()) == all && BCDJITRules.builtInBlock(p()) == nil && BCDJITRules.shortcutAvailable(p()), "on a device: every method and the shortcut")
// Inside LiveContainer: no built-in helper, so no Automatic either, no shortcut.
expect(BCDJITRules.offered(p(lc: true)) == [.stikDebug] && BCDJITRules.builtInBlock(p(lc: true)) == .liveContainer
       && !BCDJITRules.shortcutAvailable(p(lc: true)), "in LiveContainer: StikDebug only, no shortcut")
// Inside LiveContainer with its Helper Process Support (LiveContainer 3.8.13; follow-up of the night round 2026-11-11): only a proven
// ready helper opens Built-in, by hand (no Automatic); every other state is the old LiveContainer answer with its own words.
expect(BCDJITRules.lcHelperState(multitask: false, switchOn: true, prepared: true, discoveredClass: "LCGuestExtension") == .ready,
       "LiveContainer 3.8.13: the wrapper is discoverable")
expect(BCDJITRules.lcHelperState(multitask: false, switchOn: true, prepared: true, discoveredClass: "NSExtension") == .ready,
       "LiveContainer 3.8.14: a system extension object is discoverable")
expect(BCDJITRules.lcHelperState(multitask: false, switchOn: true, prepared: true, discoveredClass: nil) == .noHook,
       "LiveContainer: a failed lookup leaves the helper unavailable")
expect(BCDJITRules.lcHelperState(multitask: true, switchOn: true, prepared: true, discoveredClass: "NSExtension") == .multitask
       && BCDJITRules.lcHelperState(multitask: false, switchOn: false, prepared: true, discoveredClass: "NSExtension") == .switchOff
       && BCDJITRules.lcHelperState(multitask: false, switchOn: nil, prepared: true, discoveredClass: "NSExtension") == .tooOld
       && BCDJITRules.lcHelperState(multitask: false, switchOn: true, prepared: false, discoveredClass: "NSExtension") == .notPrepared,
       "LiveContainer: discovery still requires full-screen mode, the switch and helper preparation")
var ready = p(lc: true)
ready.lcHelper = .ready
expect(BCDJITRules.offered(ready) == [.stikDebug, .builtIn] && BCDJITRules.builtInBlock(ready) == nil && !BCDJITRules.shortcutAvailable(ready),
       "in LiveContainer, helper ready: StikDebug and Built-in, no Automatic, no shortcut")
for s in [BCDLCHelper.notAvailable, .multitask, .switchOff, .tooOld, .notPrepared, .noHook] {
    var q = p(lc: true)
    q.lcHelper = s
    expect(BCDJITRules.offered(q) == [.stikDebug] && BCDJITRules.builtInBlock(q) == .liveContainer, "in LiveContainer, helper \(s.rawValue): StikDebug only")
    expect(!BCDJITRules.lcHelperText(s).isEmpty && BCDJITRules.lcHelperText(s) != BCDJITRules.lcHelperText(.ready),
           "helper \(s.rawValue) has its own words")
}
// Outside LiveContainer the helper state cannot change a thing.
for s in [BCDLCHelper.notAvailable, .ready, .switchOff] {
    var q = p()
    q.lcHelper = s
    expect(BCDJITRules.offered(q) == all && BCDJITRules.builtInBlock(q) == nil, "outside LiveContainer, helper \(s.rawValue): every method")
}
expect(BCDJITRules.offered(p(sim: true)) == [.stikDebug] && BCDJITRules.builtInBlock(p(sim: true)) == .simulator
       && !BCDJITRules.shortcutAvailable(p(sim: true)), "simulator: no built-in helper, no shortcut")
exit(failures == 0 ? 0 : 1)
'''
swiftc = os.environ.get('SWIFTC') or (['xcrun', 'swiftc'] if shutil.which('xcrun') else None) or shutil.which('swiftc')
if swiftc:
    with tempfile.TemporaryDirectory(prefix='bcd-settings-rules-') as tmp:
        work = Path(tmp)
        (work / 'rules.swift').write_text('import Foundation\n' + rules)
        (work / 'main.swift').write_text(TEST)
        command = (swiftc if isinstance(swiftc, list) else [swiftc]) + ['-o', str(work / 'rules'), str(work / 'main.swift'), str(work / 'rules.swift')]
        built = subprocess.run(command, capture_output=True, text=True)
        require(built.returncode == 0, 'JIT rules compile on their own' + ('' if built.returncode == 0 else ': ' + built.stderr[-1500:]))
        if built.returncode == 0:
            ran = subprocess.run([str(work / 'rules')], capture_output=True, text=True)
            fails = [line for line in ran.stdout.splitlines() if line.startswith('FAIL')]
            require(ran.returncode == 0, f'JIT rules: the method list per iOS version and environment '
                    f'({ran.stdout.count("PASS")} cases)' + (f'; {fails[:5]}' if fails else ''))
else:
    require(False, 'JIT rules: no swiftc to compile them (set SWIFTC)')

# The preview app.
if shutil.which('xcrun'):
    with tempfile.TemporaryDirectory(prefix='bcd-settings-preview-') as tmp:
        built = subprocess.run([sys.executable, str(root / 'tools/ui-preview.py'), '--build-only', '--out', tmp],
                               capture_output=True, text=True)
        require(built.returncode == 0, 'the preview app builds (no screen touches the engine)'
                + ('' if built.returncode == 0 else ': ' + (built.stderr or built.stdout)[-2000:]))
else:
    require('--require-preview' not in sys.argv, 'the preview app builds (needs xcrun)')
    print('SKIP: no xcrun here, so the preview app was not built')

print(f'\ncheck-bcd-settings-accounts: {"all passed" if failures == 0 else f"{failures} failed"}')
sys.exit(1 if failures else 0)
