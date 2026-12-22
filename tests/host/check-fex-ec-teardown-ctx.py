#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX ARM64EC: no fault on a torn-down context (round 626, agent C S4).

Builds 624-625 logged `[fex-fault] pc=libarm64ecfex.dll+0x1123c4 ... fault-addr=0x0` about 50 times while a process ended
(Clair Obscur: Expedition 33's crash reporter child in HWMBZ2 and MKX1Z2, DQQR62, CDPEFN, 1FJAWW): ResetToConsistentStateImpl read
the file-scope `CTX` after it was reset. ResetToConsistentStateImpl now returns false there ("not FEX's", Wine dispatches the
exception) when `CTX` is null; with a context nothing changes.

Checks, in Source/Windows/ARM64EC/Module.cpp of the ARM64EC module source (build/src/fex-xtajit64, build/pins.txt): the three guard
lines sit once, right before the IsJIT line, inside ResetToConsistentStateImpl. auto-tune's fex-runtime-fault leaves the 624-625
teardown fault to the session's own verdict; CI runs this check.
"""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + str(detail)[:1500]) if (detail and not cond) else ''))
    ok = ok and bool(cond)


module = root / 'build/src/fex-xtajit64/Source/Windows/ARM64EC/Module.cpp'
ANCHOR = '  bool IsJIT = CTX->IsAddressInCodeBuffer(Thread, NativeContext->Pc);'
once = module.read_text()
b = once.splitlines()
check('the guard is in Module.cpp once', once.count('ec-teardown-ctx-v1 madeira-bcd') == 1)
i = b.index(ANCHOR) if ANCHOR in b else -1
check('the guard sits right before the IsJIT line and returns false when the context is null',
      i >= 3 and b[i - 3].startswith('  if (!CTX) {   // ec-teardown-ctx-v1 madeira-bcd') and b[i - 2].strip().startswith('return false;')
      and b[i - 1] == '  }', b[max(0, i - 4):i + 1])
fn = once[once.index('bool ResetToConsistentStateImpl('):]
fn = fn[:fn.index('\n}\n')]
check('...inside ResetToConsistentStateImpl', 'ec-teardown-ctx-v1 madeira-bcd' in fn and ANCHOR in fn)

rules = (root / 'build/tools/autotune_rules.py').read_text()
r = rules[rules.index('"id": "fex-runtime-fault"'):]
r = r[:r.index('\n    },\n')]
check('auto-tune\'s fex-runtime-fault leaves the 624-625 teardown fault to the session\'s own verdict',
      '"none": [s("[fex-fault] pc=libarm64ecfex.dll+0x1123c4")' in r, r[:600])
wf = (root / 'build/obj/build-definition.txt').read_text()
check('CI runs this check', 'python3 tests/host/check-fex-ec-teardown-ctx.py' in wf)
print('PASS: FEX torn-down context' if ok else 'FAILED: FEX torn-down context')
sys.exit(0 if ok else 1)
