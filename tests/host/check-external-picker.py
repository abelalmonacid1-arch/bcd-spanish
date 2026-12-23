#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The in-place External SSD folder-picker fix (app/Madeira/ExternalGamesPicker.swift).

The fix corrects the iOS folder picker's host identity when BCD is signed with a profile whose App ID
differs from Info.plist's CFBundleIdentifier, so the blue "Open" button returns the real SSD folder in
place (asCopy: false -> OpenInPlace, no -Inbox copy, no copy to the device). It must change nothing for
installs that already work and must never touch Bundle.main.bundleIdentifier (StikJITHelper.swift and
MemoryPool.m read it; changing it would break JIT and the memory host).

This compiles the pure identity decision (BCDPickerIdentityDecision; macOS with swift, which
--require-swift makes mandatory) and checks it on worked examples with GENERIC ids (never the owner's).
Run: python3 tests/host/check-external-picker.py [--require-swift]
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()

failed = []


def check(what, ok):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failed.append(what)


def read(path):
    return (root / path).read_text(encoding="utf-8")


fix = read("app/Madeira/ExternalGamesPicker.swift")


# ---------------------------------------------------------------- the decision (macOS + swift)

start = fix.index("struct BCDPickerIdentityDecision")
end = fix.index("/// Which repair the picker applies.")
decision_src = fix[start:end]

harness = "import Foundation\n\n" + decision_src + r'''

func expect(_ got: BCDPickerIdentityDecision, matches: Bool, wildcard: Bool, target: String?, _ name: String) {
    let ok = got.matches == matches && got.wildcard == wildcard && got.targetHostID == target
    print((ok ? "ok   " : "FAIL ") + name + "  got=\(got)")
    if !ok { exit(1) }
}

// A real, specific mismatch (the owner's OTA shape): the bundle id differs from the signed App ID, so the
// picker must be told the real App ID (team prefix stripped). Generic ids only; never the owner's.
expect(BCDPickerIdentityDecision.decide(entitlementAppID: "ABCDE12345.com.example.signer", bundleID: "com.thebcd69.bcd2"),
       matches: false, wildcard: false, target: "com.example.signer", "specific mismatch -> fix with the stripped App ID")

// A working install (SideStore/AltStore/Feather rewrote the bundle id to the App ID): no change.
expect(BCDPickerIdentityDecision.decide(entitlementAppID: "ABCDE12345.com.thebcd69.bcd2", bundleID: "com.thebcd69.bcd2"),
       matches: true, wildcard: false, target: nil, "match -> leave the host id alone")

// A wildcard profile already claims the bundle id's namespace: leave it alone.
expect(BCDPickerIdentityDecision.decide(entitlementAppID: "ABCDE12345.*", bundleID: "com.thebcd69.bcd2"),
       matches: false, wildcard: true, target: nil, "wildcard App ID -> no change")

// Unknown or empty entitlement, or an empty bundle id: never force anything.
expect(BCDPickerIdentityDecision.decide(entitlementAppID: nil, bundleID: "com.thebcd69.bcd2"),
       matches: true, wildcard: false, target: nil, "unreadable entitlement -> no change")
expect(BCDPickerIdentityDecision.decide(entitlementAppID: "", bundleID: "com.thebcd69.bcd2"),
       matches: true, wildcard: false, target: nil, "empty entitlement -> no change")
expect(BCDPickerIdentityDecision.decide(entitlementAppID: "ABCDE12345.com.example.signer", bundleID: ""),
       matches: false, wildcard: false, target: nil, "empty bundle id -> no change")

// A defensive case: an application-identifier with no dot at all is kept whole (real ones always carry
// the "<TeamID>." prefix, so this only guards against a malformed value).
expect(BCDPickerIdentityDecision.decide(entitlementAppID: "wholeid", bundleID: "com.thebcd69.bcd2"),
       matches: false, wildcard: false, target: "wholeid", "no-dot App ID kept whole")

print("External picker decision: all cases passed")
'''

swiftc = shutil.which("xcrun") and shutil.which("swiftc")
if sys.platform != "darwin" or not swiftc:
    if not args.require_swift:
        print("SKIP: the decision harness needs macOS and Swift.")
        sys.exit(0)
    check("macOS with swift is here for the decision harness", False)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-ext-picker-") as directory:
        d = Path(directory)
        (d / "main.swift").write_text(harness, encoding="utf-8")
        compiled = subprocess.run(["xcrun", "swiftc", "-swift-version", "5", "-o", str(d / "run"), str(d / "main.swift")],
                                  capture_output=True, text=True)
        check("the decision type compiles on the host", compiled.returncode == 0)
        if compiled.returncode != 0:
            print(compiled.stderr[-3000:])
        else:
            ran = subprocess.run([str(d / "run")], capture_output=True, text=True)
            print(ran.stdout.rstrip())
            if ran.stderr.strip():
                print(ran.stderr.rstrip()[-2000:])
            check("the decision cases pass", ran.returncode == 0)

if failed:
    print(f"\n{len(failed)} check(s) failed")
    sys.exit(1)
print("External picker: all checks passed")
