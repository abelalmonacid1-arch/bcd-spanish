#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A controller whose extendedGamepad object was replaced is read again (app/Madeira/GamepadInput.swift; Madeira #517, 58c8990).

GameController can hand a controller a new extendedGamepad object while the old one goes on reporting buttons with its sticks
at rest (an upstream device log: buttons and triggers reached the game, the sticks never left zero). BCD's slot kept the
profile it saw when the pad joined. Now every 2 s (and on each refresh) a slot whose controller's live profile is another
object reads the live one. It acts only on a replaced object; MADEIRA_XINPUT_PROFILE_CHECK = 0 restores the old way.
"""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--require-swift', action='store_true')
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
src = (root / 'app/Madeira/GamepadInput.swift').read_text()
failures = 0


def check(condition, label):
    global failures
    print(('PASS: ' if condition else 'FAIL: ') + label)
    if not condition:
        failures += 1


def cut(text, start, end):
    a = text.index(start)
    return text[a:text.index(end, a)]


decision = cut(src, '    static func staleProfileSlots(', '    /// A controller that already has a slot but a different extendedGamepad')


main = r'''
import Foundation
final class GCController {}
final class GCExtendedGamepad {}
''' + 'enum GamepadInput {\n' + decision + '}\n' + r'''
var failed = 0
func expect(_ ok: Bool, _ label: String) { print((ok ? "PASS: " : "FAIL: ") + label); if !ok { failed += 1 } }
let c0 = GCController(), c1 = GCController(), c2 = GCController()
let p0 = GCExtendedGamepad(), p1 = GCExtendedGamepad(), p2 = GCExtendedGamepad(), q1 = GCExtendedGamepad(), q0 = GCExtendedGamepad()

var r = GamepadInput.staleProfileSlots(controllers: [c0, c1, nil, nil], profiles: [p0, p1, nil, nil], live: [(c0, p0), (c1, p1)])
expect(r.isEmpty, "slots that read the live objects: nothing to do")
r = GamepadInput.staleProfileSlots(controllers: [c0, c1, nil, nil], profiles: [p0, p1, nil, nil], live: [(c0, p0), (c1, q1)])
expect(r.count == 1 && r[0].slot == 1 && r[0].profile === q1, "a replaced profile: the slot is named with the live object")
r = GamepadInput.staleProfileSlots(controllers: [c0, c1, nil, nil], profiles: [p0, p1, nil, nil], live: [(c0, q0), (c1, q1)])
expect(r.map { $0.slot } == [0, 1] && r[0].profile === q0 && r[1].profile === q1, "two replaced: both, in the live order")
r = GamepadInput.staleProfileSlots(controllers: [c0, c1, nil, nil], profiles: [p0, p1, nil, nil], live: [(c1, q1), (c0, q0)])
expect(r.map { $0.slot } == [1, 0], "...in the live list's order, whatever the slots")
r = GamepadInput.staleProfileSlots(controllers: [c0, nil, nil, nil], profiles: [p0, nil, nil, nil], live: [(c2, p2)])
expect(r.isEmpty, "a controller with no slot is the join's business, not this check's")
r = GamepadInput.staleProfileSlots(controllers: [c0, c1, nil, nil], profiles: [p0, p1, nil, nil], live: [])
expect(r.isEmpty, "no live controller: nothing")
r = GamepadInput.staleProfileSlots(controllers: [nil, nil, nil, nil], profiles: [nil, nil, nil, nil], live: [(c0, p0)])
expect(r.isEmpty, "no slot taken: nothing")
r = GamepadInput.staleProfileSlots(controllers: [nil, c0, nil, nil], profiles: [nil, p0, nil, nil], live: [(c0, p0)])
expect(r.isEmpty, "a controller in slot 1 that reads its live profile: nothing")
r = GamepadInput.staleProfileSlots(controllers: [nil, c0, nil, nil], profiles: [nil, nil, nil, nil], live: [(c0, p0)])
expect(r.count == 1 && r[0].slot == 1 && r[0].profile === p0, "a slot with a controller and no profile reads the live one")
r = GamepadInput.staleProfileSlots(controllers: [c0, nil, nil, nil, c1], profiles: [p0, nil, nil, nil], live: [(c1, q1)])
expect(r.isEmpty, "a slot beyond the profiles is skipped, not a crash")
if failed > 0 { print("\(failed) failure(s)"); exit(1) }
'''

compiler = os.environ.get('SWIFTC') or shutil.which('swiftc')
if compiler:
    with tempfile.TemporaryDirectory(prefix='bcd-gamepad-profile-') as directory:
        path = Path(directory) / 'main.swift'
        path.write_text(main)
        binary = Path(directory) / 'profile'
        built = subprocess.run([compiler, str(path), '-o', str(binary)], capture_output=True, text=True)
        check(built.returncode == 0, 'the production decision compiles with stand-in controller classes')
        if built.returncode:
            print(built.stderr[-3000:])
        else:
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            print(result.stdout, end='')
            check(result.returncode == 0, 'the decision behaves')
elif args.require_swift:
    raise SystemExit('Swift compiler required for the profile decision')
else:
    print('SKIP: Swift compiler unavailable locally; macOS CI runs this check with --require-swift')

if failures:
    raise SystemExit(f'{failures} check(s) failed')
print('All gamepad-profile checks passed')
