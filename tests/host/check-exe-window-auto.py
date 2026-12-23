#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""exe-window-auto: the executable window for a large fixed-address program (StikJITHelper.swift).

A game whose main program has its relocations stripped can only run at 0x140000000, in the executable window. The window is
128 MB; a larger program (The Adventures of Elliot's Elliot-Win64-Shipping.exe, 473 MB; MapleStory.exe, 183 MB) overlapped the
JIT pool and failed to load with c0000018. BCD already widens the window from `exe-window-mb` in the game's own file (and
auto-tune adds that line after the failure). The setting checked here:
  - exe-window-auto: every launch (a BCD Dock launch, and from build 680 a library launch) reads the PE headers of the programs
    in the game's folder (StikJITHelper.fixedBaseWindowMB) and widens the window to the largest fixed-address one, in 16 MB
    steps; an exe-window-mb of the game's own wins. On by default from build 680 (the owner, 2026-11-19, round 677 S1-S2: every
    such program failed its first start until a row or auto-tune's second start gave it a window); 0 in the game's file or
    bcd.cfg turns it off. It only acts when a fixed-base program larger than the window is in the folder, which cannot load
    today.
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("  " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


stik = (APP / "StikJITHelper.swift").read_text()

# ---- the measurement
a = stik.index("    static func fixedBaseWindowMB(in folder: URL) -> (mb: Int, exe: String)? {")
fn = stik[a:stik.index("\n    }\n", a) + 7]
swiftc = shutil.which("xcrun") and ["xcrun", "swiftc"] or (shutil.which("swiftc") and ["swiftc"])
if not swiftc:
    check("swiftc is here for the Swift part", not args.require_swift)
else:
    def pe(base=0x140000000, size=473 << 20, stripped=True, reloc_dir=False, magic=0x20B, machine=0x8664, dll=False):
        b = bytearray(1024)
        b[0:2] = b"MZ"
        struct.pack_into("<I", b, 0x3C, 0x80)
        b[0x80:0x84] = b"PE\0\0"
        struct.pack_into("<H", b, 0x84, machine)
        characteristics = 0x0002 | (0x0001 if stripped else 0) | (0x2000 if dll else 0)
        struct.pack_into("<H", b, 0x80 + 22, characteristics)
        opt = 0x80 + 24
        struct.pack_into("<H", b, opt, magic)
        struct.pack_into("<Q", b, opt + 24, base)
        struct.pack_into("<I", b, opt + 56, size)
        struct.pack_into("<II", b, opt + 112 + 5 * 8, 0x1000 if reloc_dir else 0, 0x200 if reloc_dir else 0)
        return bytes(b)

    scenarios = {
        "elliot": ({"Binaries/Win64/Elliot-Win64-Shipping.exe": pe(), "Launcher.exe": pe(size=2 << 20), "readme.txt": b"x"}, "480:Elliot-Win64-Shipping.exe"),
        "rounding": ({"a.exe": pe(size=(128 << 20) + 1)}, "144:a.exe"),
        "largest": ({"small.exe": pe(size=200 << 20), "big.exe": pe(size=300 << 20), "mid.exe": pe(size=250 << 20)}, "304:big.exe"),
        "fits": ({"a.exe": pe(size=128 << 20), "b.exe": pe(size=100 << 20)}, "none"),
        "relocatable": ({"a.exe": pe(stripped=False, reloc_dir=True, size=600 << 20)}, "none"),
        "no-reloc-dir": ({"a.exe": pe(stripped=False, reloc_dir=False, size=300 << 20)}, "304:a.exe"),
        "32bit": ({"a.exe": pe(magic=0x10B, size=300 << 20)}, "none"),
        "based-elsewhere": ({"low.exe": pe(base=0x400000, size=300 << 20), "high.exe": pe(base=0x180000000, size=300 << 20)}, "none"),
        "not-an-exe": ({"a.dll": pe(size=300 << 20), "b.bin": pe(size=300 << 20), "c.exe": b"not a PE at all", "d.exe": b""}, "none"),
        "hidden": ({".hidden/a.exe": pe(size=300 << 20)}, "none"),
        "empty": ({}, "none"),
    }
    w0 = stik.index("    static func exeWindowAutoWanted(_ value: String?) -> Bool {")
    wanted_fn = stik[w0:stik.index("\n    }\n", w0) + 7]
    harness = '''import Foundation
enum StikJITHelper {
''' + fn + wanted_fn + '''
}
if CommandLine.arguments[1] == "--wanted" {
    let values: [String?] = [nil, "", " ", "1", "on", "yes", "true", "0", "off", "OFF", "no", "false", " 0 "]
    print(values.map { StikJITHelper.exeWindowAutoWanted($0) ? "1" : "0" }.joined())
    exit(0)
}
let folder = URL(fileURLWithPath: CommandLine.arguments[1])
if let r = StikJITHelper.fixedBaseWindowMB(in: folder) { print("\\(r.mb):\\(r.exe)") } else { print("none") }
'''
    with tempfile.TemporaryDirectory(prefix="exe-window-auto-") as tmp:
        t = Path(tmp)
        (t / "main.swift").write_text(harness)
        b = subprocess.run(swiftc + ["-O", str(t / "main.swift"), "-o", str(t / "m")], capture_output=True, text=True)
        check("fixedBaseWindowMB builds on the host", b.returncode == 0, b.stderr[-1500:])
        if b.returncode == 0:
            for name, (files, want) in scenarios.items():
                d = t / name
                d.mkdir()
                for rel, data in files.items():
                    f = d / rel
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_bytes(data)
                r = subprocess.run([str(t / "m"), str(d)], capture_output=True, text=True)
                check("%s: %s" % (name, want), r.stdout.strip() == want, r.stdout + r.stderr)
            r = subprocess.run([str(t / "m"), str(t / "no-such-folder")], capture_output=True, text=True)
            check("a folder that does not exist gives nothing", r.stdout.strip() == "none", r.stdout + r.stderr)
            r = subprocess.run([str(t / "m"), "--wanted"], capture_output=True, text=True)
            check("exe-window-auto is on unless the value says off: unset, empty, 1/on/yes/true on; 0/off/no/false (any case, spaces) off",
                  r.stdout.strip() == "1111111000000", r.stdout + r.stderr)

print("PASS: exe window auto" if ok else "FAIL: exe window auto")
sys.exit(0 if ok else 1)
