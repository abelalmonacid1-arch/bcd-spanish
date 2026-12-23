#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The experimental Amazon Games store (Porthole port, item 13; app/Madeira/SwiftAmazon/). No Amazon account, no network."""
from pathlib import Path
import lzma
import shutil
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"
failures = []


def check(what, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + what + (f"\n      {detail}" if detail and not cond else ""))
    if not cond:
        failures.append(what)
    return cond


def varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def field(number, value):
    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    if isinstance(value, str):
        value = value.encode()
    return varint(number << 3 | 2) + varint(len(value)) + value


def manifest(files, dirs=()):
    package = field(1, "game")
    for path, size, digest in files:
        package += field(2, field(1, path) + field(3, size) + field(5, field(1, 0) + field(2, digest)))
    for d in dirs:
        package += field(3, field(1, d))
    return field(1, package) + field(1, field(1, "second package, ignored"))


swiftc = shutil.which("swiftc")
openssl = shutil.which("openssl")
if not swiftc or not openssl:
    check("swiftc and openssl for the behaviour checks", "--require-swift" not in sys.argv)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-amazon-") as tmp:
        t = Path(tmp)
        import hashlib
        a, b = b"hello amazon", b"\x00" * 3
        body = manifest([("Bin\\Game.exe", len(a), hashlib.sha256(a).digest()), ("fuel.json", len(b), hashlib.sha256(b).digest())], ["Bin", "Data"])
        packed = lzma.compress(body, format=lzma.FORMAT_XZ)
        for name in ("key", "other"):
            subprocess.run([openssl, "genrsa", "-out", str(t / f"{name}.pem"), "2048"], check=True, capture_output=True)
            subprocess.run([openssl, "rsa", "-in", str(t / f"{name}.pem"), "-pubout", "-outform", "DER", "-out", str(t / f"{name}.spki")],
                           check=True, capture_output=True)
        (t / "body").write_bytes(body)
        subprocess.run([openssl, "dgst", "-sha256", "-sign", str(t / "key.pem"), "-out", str(t / "sig"), str(t / "body")], check=True)
        signature = (t / "sig").read_bytes()
        header = field(1, field(1, 1)) + field(2, field(1, 0) + field(2, hashlib.sha256(body).digest())) + field(3, field(1, 0) + field(2, signature))
        good = len(header).to_bytes(4, "big") + header + packed
        (t / "good.proto").write_bytes(good)
        bad = bytearray(good)
        bad[-40] ^= 1                                   # inside the packed body: it no longer unpacks or no longer matches
        (t / "bad.proto").write_bytes(bytes(bad))
        tampered_body = manifest([("..\\evil.exe", 1, hashlib.sha256(b"x").digest())])
        evil = len(header).to_bytes(4, "big") + header + lzma.compress(tampered_body, format=lzma.FORMAT_XZ)
        (t / "evil.proto").write_bytes(evil)
        stub = t / "stub.swift"
        stub.write_text("import Foundation\nstruct LogEntry { enum Level { case info, error } }\n"
                        "final class LogStore { nonisolated(unsafe) static let shared = LogStore(); var lines: [String] = []\n"
                        "    func log(_ m: String, level: LogEntry.Level = .info) { lines.append(m) } }\n")
        exe = t / "bcd-amazon-checks"
        r = subprocess.run([swiftc, "-parse-as-library", "-swift-version", "5", "-o", str(exe), str(stub),
                            str(APP / "SwiftAmazon/AmazonManifest.swift"), str(APP / "SwiftAmazon/AmazonAuth.swift"),
                            str(APP / "SwiftAmazon/AmazonAPI.swift"), str(R / "tests/host/bcd_amazon_checks.swift")], capture_output=True, text=True)
        if check("the store's own files compile on the host with the harness", r.returncode == 0, (r.stderr or r.stdout)[-3000:]):
            r = subprocess.run([str(exe), str(t)], capture_output=True, text=True, timeout=120)
            for line in r.stdout.splitlines():
                if line.startswith("FAIL"):
                    print("  " + line)
            n = sum(1 for l in r.stdout.splitlines() if l.startswith("PASS"))
            check(f"the Swift harness: {n} checks, none failing", r.returncode == 0 and "ALL PASS" in r.stdout, r.stdout[-2000:])

print("FAILED: Amazon Games" if failures else "PASS: Amazon Games")
sys.exit(1 if failures else 0)
