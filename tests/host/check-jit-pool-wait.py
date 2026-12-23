#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The JIT memory request that the external debugger never answers (night round 2026-11-11, M7: A2 S1, A4 S3, G10 S10, A5 S8).

The pool request is a BRK #0xf00d that StikDebug (BCD's script, madeira-jit.js) answers; when it does not, the whole process stays stopped inside
the request, so nothing can be drawn or logged from inside it (25 of 769 archive starts: 40GTCK, K1S139, MWSY45, XBQFH4, 1Z6JQQ, YPH36Q, QA2DT6,
WAEQRS, 9B60CH = 5VGNK5, E07N6M = JVFX4W, W7Z1Y7, RHF21M ...). The cause is StikDebug's; what BCD can do is on either side of the request.
"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
app = root / 'app/Madeira'
SWIFTC = os.environ.get('SWIFTC') or shutil.which('swiftc') or str(Path.home() / '.local/share/swiftly/bin/swiftc')
failures = 0


def require(condition, label, detail=''):
    global failures
    print(('PASS: ' if condition else 'FAIL: ') + label + (('\n      ' + str(detail)[:1500]) if (detail and not condition) else ''))
    if not condition:
        failures += 1


def block(text, header_text):
    p = text.index(header_text)
    a = text.index('{', p)
    n, b = 1, a + 1
    while n:
        n += (text[b] == '{') - (text[b] == '}')
        b += 1
    return text[p:b]


helper = (app / 'StikJITHelper.swift').read_text(encoding='utf-8')
rec = (app / 'BCDSessionRecorderLive.swift').read_text(encoding='utf-8')
rules = block(helper, 'enum JITRequestRules {')
trail = rec[rec.index('enum BCDBrkTrail {'):]
trail = trail[:trail.index('\n}\n') + 3]

# ------------------------------------------------------------------ 1. Swift: the rules
swift = r'''
import Foundation
var failures = 0
func require(_ condition: @autoclosure () -> Bool, _ label: String) {
    if condition() { print("PASS: " + label) } else { print("FAIL: " + label); failures += 1 }
}
typealias J = JITRequestRules

@main struct Checks {
    static func main() {
        // ---- the risky path
        require(J.risk(external: false, attachAgeSeconds: 70, thermalSerious: true) == nil, "the built-in helper is never on the risky path (0 of 28 hot starts failed)")
        require(J.risk(external: true, attachAgeSeconds: 5, thermalSerious: false) == nil && J.risk(external: true, attachAgeSeconds: 24, thermalSerious: false) == nil,
                "StikDebug, a fresh attach, a cool phone: nothing (93 % of the starts)")
        require(J.risk(external: true, attachAgeSeconds: 25, thermalSerious: false) == J.Risk(ageSeconds: 25, hot: false)
                && J.risk(external: true, attachAgeSeconds: 70, thermalSerious: false) == J.Risk(ageSeconds: 70, hot: false), "1Z6JQQ: a 70 s old attach is risky")
        require(J.risk(external: true, attachAgeSeconds: 3, thermalSerious: true) == J.Risk(ageSeconds: 3, hot: true), "a fresh attach on a hot phone is risky")
        require(J.risk(external: true, attachAgeSeconds: nil, thermalSerious: false) == nil && J.risk(external: true, attachAgeSeconds: nil, thermalSerious: true) != nil,
                "an unknown age counts as not old")
        // ---- the lines
        require(J.ageLineTail(method: "stikdebug", thermal: 2) == " method=stikdebug thermal=2", "[jit-age] gets the method and the heat state")
        require(J.requestLine(region: "A", sizeMB: 592, attempt: 0, ageSeconds: 55, source: "at-start", method: "stikdebug")
                == "[jit-pool] request A: size=592MB attempt=0 attach-age=55s source=at-start method=stikdebug", "the line before a request (40GTCK's numbers)")
        require(J.requestLine(region: "C", sizeMB: 64, attempt: nil, ageSeconds: nil, source: nil, method: "?")
                == "[jit-pool] request C: size=64MB attempt=- attach-age=?s source=? method=?", "unknowns are question marks")
        require(J.trailContext(method: "stikdebug", ageSeconds: 13, source: "enable-jit", liveContainer: true, os: "27.2.0", footprintMB: 310)
                == "method=stikdebug attach-age=13s source=enable-jit lc=1 ios=27.2.0 foot=310MB", "the trail record's context")
        exit(failures == 0 ? 0 : 1)
    }
}
'''

# ------------------------------------------------------------------ 2. the trail with a context
trail_driver = r'''
import Foundation
func os_proc_available_memory() -> Int { 3 << 30 }
''' + trail + r'''
let dir = CommandLine.arguments[1]
BCDBrkTrail.url = URL(fileURLWithPath: dir + "/jit-brk-last.txt")
BCDBrkTrail.begin(site: 864, size: 592 << 20, attempt: 0, region: "A")
print("plain " + (BCDBrkTrail.takeUnfinished() ?? "nil"))
BCDBrkTrail.context = { "method=stikdebug attach-age=55s source=at-start lc=1 ios=27.2.0 foot=310MB" }
BCDBrkTrail.begin(site: 864, size: 592 << 20, attempt: 0, region: "A")
print("context " + (BCDBrkTrail.takeUnfinished() ?? "nil"))
'''
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / 'rules.swift').write_text('import Foundation\n' + rules + '\n')
    (tmp / 'main.swift').write_text(swift)
    r = subprocess.run([SWIFTC, '-parse-as-library', '-o', str(tmp / 'rules'), str(tmp / 'rules.swift'), str(tmp / 'main.swift')],
                       capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stderr[-3000:])
        require(False, 'the Swift rules compile')
    else:
        r = subprocess.run([str(tmp / 'rules')], capture_output=True, text=True)
        sys.stdout.write(r.stdout)
        if r.returncode:
            sys.stdout.write(r.stderr[-2000:])
            failures += 1
    (tmp / 'trail').mkdir()
    (tmp / 'trail' / 'main.swift').write_text(trail_driver)
    r = subprocess.run([SWIFTC, '-o', str(tmp / 'trailbin'), str(tmp / 'trail' / 'main.swift')], capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stderr[-3000:])
        require(False, 'the trail compiles on the host')
    else:
        out = subprocess.run([str(tmp / 'trailbin'), str(tmp)], capture_output=True, text=True).stdout.splitlines()
        got = dict((l.split(' ', 1) + [''])[:2] for l in out)
        plain = got.get('plain', '')
        ctx = got.get('context', '')
        require(plain.startswith('begin site=L864 region=A size=592MB attempt=0 uptime=') and plain.endswith(' avail=3072MB'),
                'without a context the record is as before (the older readers and check-jit-brk-trail.py)', out)
        require(ctx.startswith('begin site=L864 region=A size=592MB attempt=0 uptime=') and ' avail=3072MB method=stikdebug attach-age=55s source=at-start lc=1 ios=27.2.0 foot=310MB' in ctx
                and ctx.endswith('foot=310MB') and ctx.count('\n') == 0, 'with a context its fields come last, after avail=', out)

print(f'\n{"PASS" if failures == 0 else "FAIL"}: jit pool wait ({failures} failure(s))')
sys.exit(1 if failures else 0)
