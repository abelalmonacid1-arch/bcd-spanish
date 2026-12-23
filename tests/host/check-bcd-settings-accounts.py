#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The JIT rules of BCD's Settings, and the build of the preview app, on the host.

The rules part of app/Madeira/BCDJIT.swift is compiled on its own and run: per iOS version, device
and environment it gives the methods that work there, on-device pairing, the shortcut and StikDebug's
Always Run Scripts. tools/ui-preview.py --build-only then builds the preview app (app/BCDPreview);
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
func p(_ major: Int, _ model: String, lc: Bool = false, sim: Bool = false) -> BCDJITPlatform {
    BCDJITPlatform(osMajor: major, osMinor: 0, model: model, inLiveContainer: lc, simulator: sim)
}
let all: [BCDJITMethodChoice] = [.automatic, .stikDebug, .builtIn]
// iOS 18: StikDebug alone, and it needs Always Run Scripts on every device.
for model in ["iPhone11,2", "iPhone14,2", "iPhone15,2", "iPhone17,1", "iPad13,4", "iPad14,5", "iPad16,3"] {
    expect(BCDJITRules.offered(p(18, model)) == [.stikDebug], "iOS 18 \(model): StikDebug only")
    expect(BCDJITRules.needsAlwaysRunScripts(p(18, model)), "iOS 18 \(model): Always Run Scripts")
    expect(BCDJITRules.builtInBlock(p(18, model)) == .needsIOS26, "iOS 18 \(model): Built-in needs iOS 26")
    expect(!BCDJITRules.canPairOnDevice(p(18, model)) && !BCDJITRules.shortcutAvailable(p(18, model)), "iOS 18 \(model): no pairing here, no shortcut")
}
// iOS 26: every method; Always Run Scripts on the devices StikDebug counts as without TXM.
for (model, scripts) in [("iPhone12,1", false), ("iPhone13,2", false), ("iPhone14,1", false), ("iPhone14,2", true), ("iPhone14,7", true),
                         ("iPhone15,2", true), ("iPhone18,2", true), ("iPad13,4", false), ("iPad14,1", false), ("iPad14,4", false),
                         ("iPad14,5", true), ("iPad16,3", true), ("iPad8,11", false)] {
    let platform = p(26, model)
    expect(BCDJITRules.offered(platform) == all, "iOS 26 \(model): Automatic, StikDebug and Built-in")
    expect(BCDJITRules.stikDebugRunsScripts(platform) == scripts, "iOS 26 \(model): StikDebug runs the script by itself = \(scripts)")
    expect(BCDJITRules.needsAlwaysRunScripts(platform) == !scripts, "iOS 26 \(model): Always Run Scripts = \(!scripts)")
    expect(!BCDJITRules.canPairOnDevice(platform) && !BCDJITRules.shortcutAvailable(platform), "iOS 26 \(model): no pairing here, no shortcut")
}
// iOS 27 and later: every method, pairing on the device, the shortcut; Always Run Scripts only on iPad8,11/12.
for major in [27, 28] {
    for (model, scripts) in [("iPhone18,2", true), ("iPhone12,1", true), ("iPad8,10", true), ("iPad8,11", false), ("iPad8,12", false)] {
        let platform = p(major, model)
        expect(BCDJITRules.offered(platform) == all, "iOS \(major) \(model): every method")
        expect(BCDJITRules.needsAlwaysRunScripts(platform) == !scripts, "iOS \(major) \(model): Always Run Scripts = \(!scripts)")
        expect(BCDJITRules.canPairOnDevice(platform) && BCDJITRules.shortcutAvailable(platform), "iOS \(major) \(model): pairing here and the shortcut")
    }
}
// Inside LiveContainer: no built-in helper, so no Automatic either, no shortcut.
for major in [18, 26, 27] {
    let platform = p(major, "iPhone15,2", lc: true)
    expect(BCDJITRules.offered(platform) == [.stikDebug], "iOS \(major) in LiveContainer: StikDebug only")
    expect(BCDJITRules.builtInBlock(platform) == (major < 26 ? .needsIOS26 : .liveContainer), "iOS \(major) in LiveContainer: why Built-in is out")
    expect(!BCDJITRules.canPairOnDevice(platform) && !BCDJITRules.shortcutAvailable(platform), "iOS \(major) in LiveContainer: no pairing here, no shortcut")
}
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
for major in [26, 27] {
    var ready = p(major, "iPhone15,2", lc: true)
    ready.lcHelper = .ready
    expect(BCDJITRules.offered(ready) == [.stikDebug, .builtIn] && BCDJITRules.builtInBlock(ready) == nil,
           "iOS \(major) in LiveContainer, helper ready: StikDebug and Built-in, no Automatic")
    expect(BCDJITRules.canPairOnDevice(ready) == (major >= 27) && !BCDJITRules.shortcutAvailable(ready),
           "iOS \(major) in LiveContainer, helper ready: pairing here on iOS 27, still no shortcut")
    for s in [BCDLCHelper.notAvailable, .multitask, .switchOff, .tooOld, .notPrepared, .noHook] {
        var q = p(major, "iPhone15,2", lc: true)
        q.lcHelper = s
        expect(BCDJITRules.offered(q) == [.stikDebug] && BCDJITRules.builtInBlock(q) == .liveContainer && !BCDJITRules.canPairOnDevice(q),
               "iOS \(major) in LiveContainer, helper \(s.rawValue): StikDebug only")
        expect(!BCDJITRules.lcHelperText(s).isEmpty && BCDJITRules.lcHelperText(s) != BCDJITRules.lcHelperText(.ready),
               "helper \(s.rawValue) has its own words")
    }
}
var old18 = p(18, "iPhone15,2", lc: true)
old18.lcHelper = .ready
expect(BCDJITRules.builtInBlock(old18) == .needsIOS26 && BCDJITRules.offered(old18) == [.stikDebug], "iOS 18 in LiveContainer: the helper state changes nothing")
// Outside LiveContainer the helper state cannot change a thing.
for s in [BCDLCHelper.notAvailable, .ready, .switchOff] {
    var q = p(27, "iPhone18,2")
    q.lcHelper = s
    expect(BCDJITRules.offered(q) == all && BCDJITRules.builtInBlock(q) == nil, "outside LiveContainer, helper \(s.rawValue): every method")
}
expect(BCDJITRules.offered(p(27, "x86_64", sim: true)) == [.stikDebug] && BCDJITRules.builtInBlock(p(27, "arm64", sim: true)) == .simulator
       && !BCDJITRules.shortcutAvailable(p(27, "arm64", sim: true)), "simulator: no built-in helper, no shortcut")
expect(BCDJITRules.model("iPhone14,2")! == ("iPhone", 14, 2) && BCDJITRules.model("x86_64") == nil && BCDJITRules.model("iPad8,11")! == ("iPad", 8, 11)
       && BCDJITRules.model("iPhone") == nil && BCDJITRules.model("iPhone14,") == nil, "model numbers are read whole or not at all")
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
