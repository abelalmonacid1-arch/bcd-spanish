#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The display rate meter in the log (DisplayRateMeter, cut from app/Madeira/ProMotionIntent.swift, compiled and run on the host).

The meter logs what the display link was granted ("granted N Hz", "-- BELOW the request") and what the main run loop received
("arrived", "-- callbacks arrived late"), 12 lines a session at most.
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
pm = (root / "app/Madeira/ProMotionIntent.swift").read_text()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


b = pm.index("// display-rate-meter:begin")
e = pm.index("// display-rate-meter:end")
meter = pm[b:e]
HARNESS = r'''
import Foundation
var failed = 0
func check(_ ok: Bool, _ what: String) { print((ok ? "ok   " : "FAIL ") + what); if !ok { failed += 1 } }
func run(hz: Double, seconds: Double, start: Double = 100, dropEvery: Int = 0, meter: inout DisplayRateMeter) -> [String] {
    var out: [String] = []; var t = start; var n = 0
    while t < start + seconds {
        n += 1
        if dropEvery == 0 || n % dropEvery != 0 {
            if let l = meter.note(timestamp: t, targetTimestamp: t + 1 / hz, preferred: 120, panelMax: 120) { out.append(l) }
        }
        t += 1 / hz
    }
    return out
}
var m = DisplayRateMeter()
var l = run(hz: 120, seconds: 5, meter: &m)
check(l.count == 1 && l[0].contains("granted 120.0 Hz") && !l[0].contains("--"), "120 Hz: one line after 2 s, no warning: \(l.first ?? "-")")
l = run(hz: 120, seconds: 60, start: 200, meter: &m)
check(l.count <= 3, "steady 120 Hz for 60 s: quiet (at most one repeat per 20 s): \(l.count) lines")
m.reset(); l = run(hz: 60, seconds: 4, meter: &m)
check(l.count == 1 && l[0].contains("granted 60.0 Hz") && l[0].contains("BELOW the request"), "60 Hz granted for a 120 Hz request is flagged: \(l.first ?? "-")")
l += run(hz: 120, seconds: 6, start: 120, meter: &m)
check(l.count == 2 && l[1].contains("granted 120.0 Hz"), "a move from 60 to 120 Hz is logged once more")
m.reset(); l = run(hz: 120, seconds: 4, dropEvery: 3, meter: &m)
check(l.count == 1 && l[0].contains("granted 120.0 Hz") && l[0].contains("callbacks arrived late"), "a late main thread is told apart from a slow panel: \(l.first ?? "-")")
m.reset(); _ = run(hz: 120, seconds: 3, meter: &m)
let before = m.lines
l = run(hz: 120, seconds: 3, start: 300, meter: &m)
check(before == 1 && l.count <= 1 && !(l.first ?? "").contains("BELOW"), "a long pause does not read as a low rate")
m.reset(); var many = 0
for k in 0..<40 { let hz = k % 2 == 0 ? 120.0 : 60.0; many += run(hz: hz, seconds: 3, start: Double(1000 + k * 10), meter: &m).count }
check(many == DisplayRateMeter.maxLines, "never more than \(DisplayRateMeter.maxLines) lines a session: \(many)")
m.reset()
check(m.note(timestamp: 1, targetTimestamp: 1.008, preferred: 120, panelMax: 120) == nil && m.note(timestamp: 1.008, targetTimestamp: 1.016, preferred: 120, panelMax: 120) == nil, "the first callbacks log nothing")
exit(failed == 0 ? 0 : 1)
'''
swiftc = shutil.which("swiftc") or (shutil.which("xcrun") and "xcrun")
if swiftc:
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "meter.swift").write_text("import Foundation\n" + meter)
        (t / "main.swift").write_text(HARNESS)
        cmd = ([swiftc] if swiftc != "xcrun" else ["xcrun", "swiftc"]) + ["-O", str(t / "meter.swift"), str(t / "main.swift"), "-o", str(t / "meter")]
        r = subprocess.run(cmd, capture_output=True, text=True)
        check("the meter compiles on the host", r.returncode == 0, r.stderr[-2000:])
        if r.returncode == 0:
            run = subprocess.run([str(t / "meter")], capture_output=True, text=True)
            print("     " + "\n     ".join(run.stdout.strip().splitlines()))
            check("the meter's cases pass", run.returncode == 0, run.stdout[-1500:])
else:
    print("note: no swiftc; the meter was not run")
print("PASS: display rate in the log" if ok else "FAILED: display rate in the log")
sys.exit(0 if ok else 1)
