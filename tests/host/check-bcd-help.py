#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Help with a game (round 604): the guided debug run (D5), game feedback through the Feedback intake (D7) and the launch check (D6).

Behaviour (swiftc; --require-swift makes its absence a failure):
  - BCDHelpCore.swift, BCDGameHelp.swift, BCDReadinessCore.swift and BCDGraphicsScan.swift compiled with the page's rules and
    tests/host/bcd_help_checks.swift: the run's phases and lifetimes, the question's words, the feedback message (machine-readable first
    line, the numbers a message may repeat, the intake's 4000 characters), the section's rows and their locks, and the readiness rules;
  - the readiness scan on synthetic folders of real PE images (32- and 64-bit, imports and delay imports): MFC, Mono, OpenAL, PhysX, DirectX 2010;
    a redistributable folder is not read, a symbolic link is not followed.

  check-bcd-help.py [--require-swift]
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
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)) if detail and not cond else ""))
    if not cond:
        failures += 1


# ---- behaviour --------------------------------------------------------------------------------------------------
swiftc = shutil.which("swiftc")


def pe(machine, imports=(), delay=()):
    """A PE image whose import tables name `imports` and `delay` (tests/host/check-d3d9-x64-default.py's builder)."""
    pe64 = machine in (0x8664, 0xaa64)
    opt = 240 if pe64 else 224
    base = 0x1000
    imp_len = (len(imports) + 1) * 20
    del_len = (len(delay) + 1) * 32
    names_off = imp_len + del_len
    names, rvas = b"", []
    for d in list(imports) + list(delay):
        rvas.append(base + names_off + len(names))
        names += d.encode() + b"\0"
    body = bytearray(imp_len + del_len)
    for i in range(len(imports)):
        struct.pack_into("<IIIII", body, i * 20, 0, 0, 0, rvas[i], 0)
    for i in range(len(delay)):
        struct.pack_into("<II", body, imp_len + i * 32, 1, rvas[len(imports) + i])
    body += names
    raw = (len(body) + 0x1ff) & ~0x1ff
    body += b"\0" * (raw - len(body))
    hdr = bytearray(0x400)
    hdr[0:2] = b"MZ"
    struct.pack_into("<I", hdr, 60, 0x80)
    o = 0x80
    hdr[o:o + 4] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", hdr, o + 4, machine, 1, 0, 0, 0, opt, 0x2102)
    oo = o + 24
    struct.pack_into("<H", hdr, oo, 0x20b if pe64 else 0x10b)
    if pe64:
        struct.pack_into("<Q", hdr, oo + 24, 0x140000000)
    else:
        struct.pack_into("<I", hdr, oo + 28, 0x400000)
    struct.pack_into("<II", hdr, oo + 32, 0x1000, 0x200)
    struct.pack_into("<II", hdr, oo + 56, 0x1000 + raw, 0x400)
    ndir = oo + (108 if pe64 else 92)
    struct.pack_into("<I", hdr, ndir, 16)
    dd = oo + (112 if pe64 else 96)
    if imports:
        struct.pack_into("<II", hdr, dd + 8, base, imp_len)
    if delay:
        struct.pack_into("<II", hdr, dd + 13 * 8, base + imp_len, del_len)
    sec = oo + opt
    hdr[sec:sec + 8] = b".idata\0\0"
    struct.pack_into("<IIIIIIHHI", hdr, sec + 8, len(body), base, raw, 0x400, 0, 0, 0, 0, 0x40000040)
    return bytes(hdr) + bytes(body)


X64, X86 = 0x8664, 0x14c
if not swiftc:
    check(not args.require_swift, "swiftc on the host (behaviour checks)")
else:
    with tempfile.TemporaryDirectory(prefix="bcd-help-") as t:
        t = Path(t)
        src = t / "src"
        src.mkdir()
        page_text = (APP / "BCDGamePage.swift").read_text()
        start_at = page_text.index("// MARK: - The page's rules")
        end_at = page_text.index("// MARK: - Opening the page")
        (src / "Rules.swift").write_text("import Combine\nimport Foundation\nimport SwiftUI\n\n" + page_text[start_at:end_at])
        for n in ("BCDStore.swift", "BCDGameDLC.swift", "BCDHelpCore.swift", "BCDGameHelp.swift", "BCDReadinessCore.swift", "BCDGraphicsScan.swift"):
            shutil.copy(APP / n, src / n)
        shutil.copy(R / "tests/host/bcd_help_checks.swift", src / "Harness.swift")
        exe = t / "help"
        b = subprocess.run(["xcrun", "swiftc", "-parse-as-library", "-swift-version", "5", "-o", str(exe)] + sorted(str(p) for p in src.glob("*.swift")),
                           capture_output=True, text=True)
        check(b.returncode == 0, "the help rules, the section and the launch check compile on the host with the page's rules", b.stderr[-2500:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            oks = [l for l in r.stdout.splitlines() if l.startswith("ok")]
            bad = [l for l in r.stdout.splitlines() if l.startswith("FAIL") or l.startswith("     ")]
            check(r.returncode == 0 and len(oks) >= 50, f"help rules: {len(oks)} checks", "\n      ".join(bad[:14]))

            def scan(folder, *flags):
                out = subprocess.run([str(exe), "scan", str(folder), *flags], capture_output=True, text=True, timeout=60).stdout
                return out.splitlines()

            # a game folder of real PE images
            g = t / "game"
            (g / "bin").mkdir(parents=True)
            (g / "game.exe").write_bytes(pe(X64, imports=["kernel32.dll", "d3d11.dll"]))
            (g / "bin" / "tool.dll").write_bytes(pe(X64, imports=["kernel32.dll", "MFC140U.dll"]))
            lines = scan(g)
            check(lines[0].startswith("modules=2 ") and lines[1] == "findings=mfc64", "a 64-bit DLL two levels in that imports mfc140u.dll: MFC is missing", str(lines))
            check(scan(g, "vc")[1] == "findings=", "... and Microsoft's Visual C++ runtime is enough", str(scan(g, "vc")))
            (g / "mfc140u.dll").write_bytes(pe(X64, imports=["kernel32.dll"]))
            check(scan(g)[1] == "findings=", "... and so is a copy the game carries itself", str(scan(g)))
            h = t / "old"
            h.mkdir()
            (h / "old.exe").write_bytes(pe(X86, imports=["kernel32.dll", "openal32.dll", "xactengine2_1.dll"], delay=["physxloader.dll"]))
            check(scan(h)[1] == "findings=openal,physx,dx2010", "a 32-bit program's imports and delay imports: OpenAL, PhysX, an older DirectX file", str(scan(h)))
            check(scan(h, "openal", "physx", "dx")[1] == "findings=", "... each gone once its runtime is installed", str(scan(h, "openal", "physx", "dx")))
            m = t / "net"
            m.mkdir()
            (m / "g.exe").write_bytes(pe(X86, imports=["mscoree.dll"]))
            (m / "Microsoft.Xna.Framework.dll").write_bytes(b"MZ-not-a-pe")
            check(scan(m)[1] == "findings=mono,xna" and scan(m, "mono", "xna")[1] == "findings=", ".NET without Wine Mono, and XNA named by the folder", str(scan(m)))
            r2 = t / "redist"
            (r2 / "_CommonRedist" / "vcredist").mkdir(parents=True)
            (r2 / "g.exe").write_bytes(pe(X64, imports=["kernel32.dll"]))
            (r2 / "_CommonRedist" / "vcredist" / "setup.exe").write_bytes(pe(X86, imports=["mfc140u.dll", "mscoree.dll"]))
            check(scan(r2)[1] == "findings=" and scan(r2)[0].startswith("modules=1 "), "a redistributable folder is not read (an installer's imports are not the game's)", str(scan(r2)))
            s = t / "links"
            s.mkdir()
            outside = t / "outside"
            outside.mkdir()
            (outside / "x.dll").write_bytes(pe(X64, imports=["mfc140u.dll"]))
            os.symlink(outside, s / "link")
            (s / "g.exe").write_bytes(pe(X64, imports=["kernel32.dll"]))
            check(scan(s)[1] == "findings=" and scan(s)[0].startswith("modules=1 "), "a symbolic link is not followed", str(scan(s)))
            e = t / "empty"
            e.mkdir()
            (e / "readme.txt").write_text("hello")
            check(scan(e) == ["modules=0 files=1 complete=true", "findings="], "a folder with no program file has nothing to say", str(scan(e)))

print("PASS: help with a game" if failures == 0 else f"FAILED: help with a game ({failures})")
sys.exit(1 if failures else 0)
