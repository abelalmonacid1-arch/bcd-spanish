#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Madeira contributors
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
# Modified by BCD (thebcd69), 2026-11-05: Madeira's check-ea-store.py for BCD's files (SwiftEA/, BCDEA/): the registry writer, the dates and
# BCD's machine choice compiled and run.
# Portions copyright 2026 ft7t8drgwf-wq: code taken from https://github.com/willfaust/Madeira (pull request #523)
# under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""Host checks for the experimental EA store in BCD. Never contacts EA.

  check-ea.py [--require-swift]
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
app = root / 'app/Madeira'
SWIFTC = os.environ.get('SWIFTC') or shutil.which('swiftc') or str(Path.home() / '.local/share/swiftly/bin/swiftc')
failures = 0


def require(condition, label):
    global failures
    print(('PASS: ' if condition else 'FAIL: ') + label)
    if not condition:
        failures += 1


# ------------------------------------------------------------------ compiled Swift
checks = r'''
import Foundation
var failures = 0
func require(_ condition: @autoclosure () -> Bool, _ label: String) {
    if condition() { print("PASS: " + label) } else { print("FAIL: " + label); failures += 1 }
}
func value(_ v: EARegistryValue) -> String { EARegistry.line(v) }

@main
struct Checks {
    static func main() throws {
        // The registry writer: Wine's own spelling.
        func s(_ key: String, _ name: String, _ text: String, follows: Bool = false) -> EARegistryValue {
            EARegistryValue(hive: .machine, key: key, name: name, data: .string(text), followsInstall: follows)
        }
        require(value(s("Software\\X", "Install Dir", "C:\\Program Files\\EA Games\\X\\")) == "\"Install Dir\"=\"C:\\\\Program Files\\\\EA Games\\\\X\\\\\"",
                "a path: backslashes doubled, as wineserver writes it")
        require(value(s("Software\\X", "", "a\"b")) == "@=\"a\\\"b\"", "the default value, a quote escaped")
        require(value(s("Software\\X", "N", "é")) == "\"N\"=\"\\xe9\"", "non-ASCII as \\x of the UTF-16 unit")
        require(value(EARegistryValue(hive: .machine, key: "Software\\X", name: "D", data: .dword(255), followsInstall: false)) == "\"D\"=dword:000000ff", "a dword")
        require(EARegistry.keys(.machine, "Software\\Electronic Arts\\Origin") == ["Software\\Electronic Arts\\Origin", "Software\\Wow6432Node\\Electronic Arts\\Origin"],
                "HKLM\\Software: both registry views")
        require(EARegistry.keys(.machine, "Software\\Wow6432Node\\A") == ["Software\\Wow6432Node\\A"] && EARegistry.keys(.user, "Software\\A") == ["Software\\A"],
                "a Wow6432Node key and a user key: one view")

        let base = "WINE REGISTRY Version 2\n;; All keys relative to \\\\Machine\n\n[Software\\\\Electronic Arts\\\\Origin] 1000\n\"ClientPath\"=\"C:\\\\old.exe\"\n\n[Software\\\\Other] 5\n\"A\"=\"1\"\n"
        let values = [
            s("Software\\Electronic Arts\\EA Desktop", "InstallSuccessful", "true"),
            s("Software\\Electronic Arts\\Origin", "InstallSuccessful", "true"),
            s("Software\\Electronic Arts\\Origin", "ClientPath", "C:\\Windows\\System32\\conhost.exe"),
            s("Software\\BioWare\\Mass Effect", "Install Dir", "C:\\Program Files\\EA Games\\Mass Effect\\", follows: true),
        ]
        let first = EARegistry.write(values, in: base, now: 2000)
        require(first.text.contains("[Software\\\\Electronic Arts\\\\EA Desktop] 2000\n\"InstallSuccessful\"=\"true\""), "a missing key is added with its value")
        require(first.text.contains("[Software\\\\Wow6432Node\\\\Electronic Arts\\\\EA Desktop] 2000"), "and in the 32-bit view")
        require(first.text.contains("[Software\\\\Electronic Arts\\\\Origin] 1000\n\"ClientPath\"=\"C:\\\\old.exe\"\n\"InstallSuccessful\"=\"true\""),
                "a missing value joins its key, a value that is there stays (ClientPath)")
        require(first.text.contains("\"Install Dir\"=\"C:\\\\Program Files\\\\EA Games\\\\Mass Effect\\\\\""), "the game's install folder")
        require(first.text.contains("[Software\\\\Other] 5\n\"A\"=\"1\"\n"), "other keys are untouched")
        let again = EARegistry.write(values, in: first.text, now: 3000)
        require(again.changed == 0 && again.text == first.text, "a second write changes nothing")
        let moved = EARegistry.write([s("Software\\BioWare\\Mass Effect", "Install Dir", "C:\\Program Files\\EA Games\\Elsewhere\\", follows: true)], in: first.text, now: 4000)
        require(moved.changed == 2 && moved.text.contains("\\\\Elsewhere\\\\") && !moved.text.contains("\\\\Mass Effect\\\\\\\\\"") , "a path that follows the install folder is corrected (both views)")
        let kept = EARegistry.write([s("Software\\BioWare\\Mass Effect", "Install Dir", "C:\\Other\\")], in: first.text, now: 5000)
        require(kept.changed == 0, "a value that does not follow the install folder is never replaced")

        // The file write: both files, the backup once.
        let prefix = FileManager.default.temporaryDirectory.appendingPathComponent("ea-registry-\(ProcessInfo.processInfo.processIdentifier)", isDirectory: true)
        try FileManager.default.createDirectory(at: prefix, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: prefix) }
        try Data(base.utf8).write(to: prefix.appendingPathComponent("system.reg"))
        let changed = try EARegistry.write(values, prefix: prefix)
        let written = try String(contentsOf: prefix.appendingPathComponent("system.reg"), encoding: .utf8)
        require(changed > 0 && written.contains("InstallSuccessful"), "system.reg is written")
        require(FileManager.default.fileExists(atPath: prefix.appendingPathComponent("system.reg.bcd-bak").path), "a one-time .bcd-bak copy is kept")
        let none = FileManager.default.temporaryDirectory.appendingPathComponent("ea-registry-none-\(ProcessInfo.processInfo.processIdentifier)", isDirectory: true)
        try FileManager.default.createDirectory(at: none, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: none) }
        let nothing = try EARegistry.write(values, prefix: none)
        require(nothing == 0, "a prefix with no registry file yet: nothing written")

        // The machine BCD's launch reports.
        var lines: [String: String] = [:]
        func choice(nvidia: Bool = false, avx: Bool = false) -> BCDEAMachine.Choice {
            BCDEAMachine.choose(line: { lines[$0] }, nvidiaSwitch: nvidia, avxSwitch: avx)
        }
        var c = choice()
        require(c.vendor == 0x106B && c.device == 0x0001 && !c.avx && !c.classicCPUID, "no choice: Apple's GPU 106B:0001, no AVX, plain CPUID")
        c = choice(nvidia: true)
        require(c.vendor == 0x10DE && c.device == 0x2544, "the NVIDIA switch: 10DE:2544")
        lines["env.DXMT_ENABLE_NVEXT"] = "1"
        c = choice()
        require(c.vendor == 0x10DE && c.device == 0x2544, "env.DXMT_ENABLE_NVEXT = 1 in the game's lines: 10DE:2544")
        lines["env.DXMT_ENABLE_NVEXT"] = "0"
        require(choice().vendor == 0x106B, "env.DXMT_ENABLE_NVEXT = 0: Apple's")
        lines["gpu-card"] = "amd"
        c = choice(nvidia: true)
        require(c.vendor == 0x1002 && c.device == 0x73DF, "a gpu-card line wins over the NVIDIA switch (AMD RX 6700 XT 1002:73DF)")
        lines["gpu-card"] = "amd-rx580"
        require(choice().device == 0x67DF, "another card: the RX 580")
        lines["gpu-card"] = "no-such-card"
        require(choice().vendor == 0x106B, "a card this build does not know: the game sees what it always saw")
        lines["gpu-card"] = "apple"
        c = choice(nvidia: true)
        require(c.vendor == 0x106B && c.device == 0x0001, "the Apple card chosen on purpose turns the NVIDIA switch off for the game")
        lines = [:]
        require(choice(avx: true).avx, "the AVX switch")
        lines["env.MADEIRA_FEX_AVX"] = "1"; require(choice().avx, "env.MADEIRA_FEX_AVX = 1")
        lines["env.MADEIRA_FEX_AVX"] = "2"; require(choice().avx, "env.MADEIRA_FEX_AVX = 2 (AVX without AVX2)")
        lines["env.MADEIRA_FEX_AVX"] = "0"; require(!choice().avx, "env.MADEIRA_FEX_AVX = 0")
        lines["env.MADEIRA_FEX_CPUID_CLASSIC"] = "1"
        require(choice().classicCPUID && BCDEAMachine.classicEDXBits == 0xC, "env.MADEIRA_FEX_CPUID_CLASSIC = 1: DE and PSE (EDX bits 2 and 3)")
        lines["env.MADEIRA_FEX_CPUID_CLASSIC"] = "2"
        require(choice().classicCPUID, "env.MADEIRA_FEX_CPUID_CLASSIC = 2: the same two bits of leaf 1 (and 1 GB pages in leaf 0x80000001, which the hash does not read)")
        for other in ["3", "0", "11", "22", "yes", ""] {
            lines["env.MADEIRA_FEX_CPUID_CLASSIC"] = other
            require(!choice().classicCPUID, "any other value (\(other)): plain")
        }

        // Dates from numbers: no ICU date formatter in the app (EAClock), the same answers as ISO8601DateFormatter's on the texts a licence has.
        let moment = Date(timeIntervalSince1970: 1793881845)
        require(EAClock.parse("2026-11-05T12:30:45Z") == moment, "a UTC time")
        require(EAClock.parse("2026-11-05T12:30:45.500Z") == moment.addingTimeInterval(0.5), "with a fraction")
        require(EAClock.parse("2026-11-05T15:30:45+03:00") == moment && EAClock.parse("2026-11-05T07:30:45-0500") == moment, "with a zone offset")
        require(EAClock.parse("2026-11-05 12:30:45") == moment && EAClock.parse(" 2026-11-05T12:30:45 ") == moment, "no zone is UTC; a space or padding is fine")
        require(EAClock.parse("2024-02-29T00:00:00Z") != nil && EAClock.parse("2025-02-29T00:00:00Z") == nil && EAClock.parse("2026-13-01T00:00:00Z") == nil
                && EAClock.parse("2026-11-05T25:00:00Z") == nil && EAClock.parse("garbage") == nil && EAClock.parse("") == nil
                && EAClock.parse("2026-11-05T12:30:45Zjunk") == nil && EAClock.parse("2026-11-05T12:30:45.Z") == nil, "leap day, a wrong day, month, hour, shape")
        require(EALicenseInfo.date("2026-11-05T12:30:45Z") == moment, "the licence's start time goes through it")
        let reference = ISO8601DateFormatter()   // a host check may build one; the app may not
        reference.formatOptions = [.withInternetDateTime]
        for text in ["1970-01-01T00:00:00Z", "1999-12-31T23:59:59Z", "2000-02-29T12:00:00Z", "2026-11-05T12:30:45Z", "2038-01-19T03:14:07Z", "2100-03-01T00:00:00Z"] {
            require(EAClock.parse(text) == reference.date(from: text), "same as ISO8601DateFormatter: \(text)")
        }
        require(EAClock.utcText(moment) == "2026-11-05T12:30:45" && EAClock.utcText(Date(timeIntervalSince1970: 0)) == "1970-01-01T00:00:00"
                && EAClock.utcText(Date(timeIntervalSince1970: -86_400)) == "1969-12-31T00:00:00" && EAClock.utcText(Date(timeIntervalSince1970: .infinity)) == "1970-01-01T00:00:00",
                "the service's system time text, before 1970 and for a value that is no date")
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        var state: UInt64 = 7
        var agree = true
        for _ in 0..<5000 {
            state = state &* 6364136223846793005 &+ 1442695040888963407
            let seconds = Double(Int64(bitPattern: state >> 20) % 8_000_000_000 - 2_000_000_000)
            let date = Date(timeIntervalSince1970: seconds)
            let c = calendar.dateComponents([.year, .month, .day, .hour, .minute, .second], from: date)
            let expected = String(format: "%04d-%02d-%02dT%02d:%02d:%02d", c.year!, c.month!, c.day!, c.hour!, c.minute!, c.second!)
            if EAClock.utcText(date) != expected || EAClock.parse(expected) != Date(timeIntervalSince1970: seconds.rounded(.down)) { agree = false; print("differs at \(seconds): \(EAClock.utcText(date)) vs \(expected)"); break }
        }
        require(agree, "5000 moments from 1906 to 2223: the text, and back, agree with the calendar")
        if failures > 0 { print("FAILURES: \(failures)"); exit(1) }
        print("PASS: all EA Swift checks")
    }
}
'''

with tempfile.TemporaryDirectory(prefix='bcd-ea-') as tmp:
    tmp = Path(tmp)
    (tmp / 'checks.swift').write_text(checks)
    if not Path(SWIFTC).exists() and not shutil.which(SWIFTC):
        if '--require-swift' in sys.argv:
            require(False, 'Swift compiler available (--require-swift)')
        else:
            print('SKIP: Swift compiler unavailable; the compiled EA checks did not run')
    else:
        exe = tmp / 'check'
        build = subprocess.run([SWIFTC, '-parse-as-library', '-swift-version', '5', '-o', str(exe),
                                str(app / 'SwiftEA/EARegistry.swift'), str(app / 'SwiftEA/EAFormats.swift'), str(app / 'BCDEA/BCDEAMachine.swift'), str(app / 'BCDGPUCards.swift'), str(tmp / 'checks.swift')])
        require(build.returncode == 0, 'EARegistry, EAFormats, BCDEAMachine and BCDGPUCards compile on the host')
        if build.returncode == 0:
            run = subprocess.run([str(exe)])
            require(run.returncode == 0, 'EA registry and machine checks pass')

if failures:
    print(f'FAILURES: {failures}')
    sys.exit(1)
print('PASS: EA store')
