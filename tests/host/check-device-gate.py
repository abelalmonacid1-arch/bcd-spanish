#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The device gate (app/Madeira/DeviceCapability.swift; gameplay.md section 1.1 of the iOS 18 audit).

A GPU with Tier 1 argument buffers (A12 and older) cannot run DXMT or the D3D12 runtime, and the
A10 cannot run the 64-bit emulator module (no LSE atomics, no LDAPR); such launches crashed with
no word why. Compiles the gate's own decision code with swiftc and checks the device matrix:
  - A14 and later: nothing refused, no notice, whatever the launch;
  - A13 (Tier 2, no Apple7): nothing refused, the one-time mesh-shader notice;
  - A12 (Tier 1): a game is refused with the GPU message, the Desktop is not;
  - A10 (Tier 1, no LSE/LRCPC): a 64-bit program gets the CPU message, a 32-bit game the GPU one,
    the Desktop starts;
  - env.MADEIRA_DEVICE_GATE = 0 refuses nothing; a CPU that does not answer is never refused;
  - the program explorer is asked to start is the first quoted path of its arguments.
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
app = root / "app/Madeira"
gate = (app / "DeviceCapability.swift").read_text()
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


def function(source, start):
    i = source.index(start)
    b = source.index("{", i)
    depth, k = 1, b + 1
    while depth:
        depth += (source[k] == "{") - (source[k] == "}")
        k += 1
    return source[i:k]


# ---- the decision, compiled -----------------------------------------------------------------
pure = gate[gate.index("enum DeviceCapability {"):gate.index("    // MARK: - This device")]
pure += "    " + function(gate, "static func quotedProgram(_ args: String) -> String? {") + "\n}\n"
tests = r'''
var failures = 0
func expect(_ c: Bool, _ what: String) { if !c { print("FAIL " + what); failures += 1 } }
typealias D = DeviceCapability
let a10 = D.Facts(tier2: false, apple7: false, lse: false, lrcpc: false)
let a12 = D.Facts(tier2: false, apple7: false, lse: true, lrcpc: true)
let a13 = D.Facts(tier2: true, apple7: false, lse: true, lrcpc: true)
let a14 = D.Facts(tier2: true, apple7: true, lse: true, lrcpc: true)
let unknown = D.Facts(tier2: true, apple7: true, lse: nil, lrcpc: nil)
let game = D.Launch(desktop: false, x64: false), game64 = D.Launch(desktop: false, x64: true)
let desktop = D.Launch(desktop: true, x64: false)
for l in [game, game64, desktop] {
    expect(D.refusal(a14, l, gateOn: true) == nil, "A14 and later: nothing refused")
    expect(D.refusal(a13, l, gateOn: true) == nil, "A13: nothing refused")
    expect(D.refusal(unknown, l, gateOn: true) == nil, "a CPU that does not answer is never refused")
    expect(D.refusal(a10, l, gateOn: false) == nil && D.refusal(a12, l, gateOn: false) == nil, "gate off: nothing refused")
}
expect(D.notice(a14) == nil, "A14: no notice")
expect(D.notice(a13) == D.meshNotice, "A13: the mesh-shader notice")
expect(D.notice(a12) == nil && D.notice(a10) == nil, "A12/A10: refused, not noticed")
expect(D.refusal(a12, game, gateOn: true) == D.gpuMessage, "A12: a game gets the GPU message")
expect(D.refusal(a12, game64, gateOn: true) == D.gpuMessage, "A12: a 64-bit game too (its CPU is fine)")
expect(D.refusal(a12, desktop, gateOn: true) == nil, "A12: the Desktop starts")
expect(D.refusal(a10, game64, gateOn: true) == D.cpuMessage, "A10: a 64-bit program gets the CPU message")
expect(D.refusal(a10, game, gateOn: true) == D.gpuMessage, "A10: a 32-bit game gets the GPU message")
expect(D.refusal(a10, desktop, gateOn: true) == nil, "A10: the Desktop starts")
expect(D.quotedProgram("/desktop=shell,1280x720 \"C:\\Games\\X\\x.exe\" -w") == "C:\\Games\\X\\x.exe", "the quoted program")
expect(D.quotedProgram("/desktop=shell,1280x720 C:\\windows\\system32\\services.exe") == nil, "no quoted program: none")
expect(D.quotedProgram("/desktop=shell,1280x720 \"\"") == nil, "an empty quote: none")
if failures == 0 { print("ok") } else { exit(1) }
'''
swiftc = shutil.which("swiftc")
if not swiftc:
    print("SKIP: no swiftc for the gate's decision (macOS CI runs it)")
else:
    with tempfile.TemporaryDirectory() as t:
        s = Path(t) / "main.swift"
        s.write_text("import Foundation\n" + pure + tests)
        exe = Path(t) / "gate"
        b = subprocess.run([swiftc, "-o", str(exe), str(s)], capture_output=True, text=True)
        check("the gate's decision compiles on its own", b.returncode == 0)
        if b.returncode:
            print(b.stderr[-3000:])
        else:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            if r.returncode:
                print(r.stdout[-3000:])
            check("the device matrix: A14+ untouched, A13 noticed, A12/A10 refused but the Desktop, gate off",
                  r.returncode == 0 and r.stdout.strip().endswith("ok"))

print("PASS: device gate" if ok else "FAILED: device gate")
sys.exit(0 if ok else 1)
