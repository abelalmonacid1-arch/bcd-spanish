#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Settings › Feedback (madeira-bcd FORK-ONLY: never in a pull request to upstream).

A message written in BCD reaches the owner through the log intake's Cloudflare Worker, the one
Send Log uses.

Behaviour:
  - FeedbackUploadCore.swift, compiled alone on the host: the person's words keep every character
    but control characters (an e-mail, an address, a path, accented letters, emoji and a line break
    stay), the body has no other field than the six, a device name never travels as the model, the
    limits hold.
The Swift part is skipped when swiftc is missing (--require-swift makes that a failure).
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app" / "Madeira"
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
ok = True


def check(a, b, detail=""):
    """check(what, cond) or check(cond, what): whichever is the sentence."""
    global ok
    what, cond = (a, b) if isinstance(a, str) else (b, a)
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


# ---- FeedbackUploadCore, compiled alone ---------------------------------------------------
DRIVER = r'''
import Foundation
var failed = false
func check(_ cond: Bool, _ what: String) {
    print((cond ? "ok   " : "FAIL ") + what)
    if !cond { failed = true }
}
typealias F = FeedbackCore
func fields(_ d: Data) -> [String: String] { (try! JSONSerialization.jsonObject(with: d)) as! [String: String] }
func fails(_ p: F.Problem, _ make: () throws -> Data) -> Bool {
    do { _ = try make(); return false } catch let e as F.Problem { return e == p } catch { return false }
}

// The person's own words: only control characters go.
check(F.clean("  hello\r\nworld\rtab\there\u{7}\u{1b}[0m\u{7f}\u{85}end \n") == "hello\nworld\ntab here[0mend",
      "clean: CR LF and CR are one line break, a tab a space, other control characters go, the ends are trimmed")
let own = ["Ali's iPhone crashes: write to ali@example.com, from 192.168.1.5, in /Users/ali/Desktop/BCD",
           "Très bien: äöüßéèç ÄÖÜÉÈÇ, ça gèle au démarrage", "emoji \u{1F600} and a family \u{1F468}\u{200D}\u{1F469}\u{200D}\u{1F467} and \u{FB01}",
           "two  spaces\tinside", "line one\n\nline three", "C:\\Users\\steamuser\\x and 76561198012345678", "東京 and العربية and ‮bidi‬"]
for text in own {
    check(F.clean(text) == text.replacingOccurrences(of: "\t", with: " "), "clean: keeps every character of \"\(text.prefix(24))…\" (an e-mail, an address, a path, a name stay)")
}
check(F.clean("\u{7}\u{1b}  \n\t") == "", "clean: control characters alone are nothing")
check(F.count("a\u{1F600}b") == 3 && F.count(String(repeating: "\u{1F600}", count: 4000)) == F.maxCharacters, "count: characters are Unicode scalars, as the intake counts them")
check(F.count(F.limited(String(repeating: "x", count: 5000))) == F.maxCharacters && F.limited("short") == "short", "limited: cut at 4000, short text untouched")
check(F.firstLine("\n\n  First line here \nsecond") == "First line here" && F.firstLine(String(repeating: "y", count: 200)).count == 80
      && F.firstLine("   ") == "", "firstLine: the first line that says something, 80 characters at most")
check(F.model("iPhone14,2") == "iPhone14,2" && F.model("iPad13,18") == "iPad13,18" && F.model("Ali's iPhone") == "unknown"
      && F.model("Ali") == "unknown" && F.model("arm64") == "unknown" && F.model("") == "unknown",
      "model: an identifier stays, a device's name or anything else is unknown")
check(F.build("570") == "570" && F.build("") == "0" && F.build("5 70") == "0" && F.build(String(repeating: "9", count: 21)) == "0", "build: the number, or 0")
check(F.isLogCode("K7Q2MX") && !F.isLogCode("k7q2mx") && !F.isLogCode("K7Q2M") && !F.isLogCode("K7Q2MU") && !F.isLogCode("K7Q2MX "), "log codes are Send Log's")

// The body.
let ok = try! F.body(kind: "bug", text: "  It crashes.\r\n", build: "570", ios: "18.1.0", model: "iPhone14,2")
check(Set(fields(ok).keys) == ["kind", "text", "build", "ios", "model"] && fields(ok)["text"] == "It crashes." && fields(ok)["kind"] == "bug"
      && fields(ok)["build"] == "570" && fields(ok)["ios"] == "18.1.0" && fields(ok)["model"] == "iPhone14,2",
      "body: kind, text, build, ios, model and nothing else")
let withLog = try! F.body(kind: "idea", text: "x", build: "570", ios: "18", model: "iPad13,4", log: "K7Q2MX")
check(Set(fields(withLog).keys) == ["kind", "text", "build", "ios", "model", "log"] && fields(withLog)["log"] == "K7Q2MX", "body: the log's code, when there is one")
let badLog = try! F.body(kind: "idea", text: "x", build: "570", ios: "18", model: "iPad13,4", log: "not a code")
check(fields(badLog)["log"] == nil, "body: something that is not a log code is left out")
let named = try! F.body(kind: "other", text: "x", build: "570", ios: "18", model: "Ali's iPhone")
check(fields(named)["model"] == "unknown", "body: a device's name never travels as the model")
check(fails(.empty) { try F.body(kind: "bug", text: " \n\u{7}", build: "1", ios: "18", model: "iPhone14,2") }, "body: nothing to say is refused")
check(fails(.badKind) { try F.body(kind: "crash", text: "x", build: "1", ios: "18", model: "iPhone14,2") }, "body: a kind other than bug, idea, other is refused")
check(fails(.tooLong) { try F.body(kind: "bug", text: String(repeating: "x", count: 4001), build: "1", ios: "18", model: "iPhone14,2") }, "body: 4001 characters are refused")
let emoji = try! F.body(kind: "bug", text: String(repeating: "\u{1F600}", count: 4000), build: "1", ios: "18", model: "iPhone14,2")
check(emoji.count <= F.maxBody, "body: 4000 emoji (16 KB) fit the 20 KB the intake takes")
let accented = try! F.body(kind: "bug", text: String(repeating: "é", count: 4000), build: "1", ios: "18", model: "iPhone14,2")
check(accented.count <= F.maxBody, "body: 4000 accented letters fit")
let full = try! F.body(kind: "bug", text: String(repeating: "x", count: 4000), build: "1", ios: "18", model: "iPhone14,2")
check(full.count <= F.maxBody && fields(full)["text"]!.count == 4000, "body: 4000 plain characters fit")
let slashes = try! F.body(kind: "bug", text: "see https://example.com/a/b", build: "1", ios: "18", model: "iPhone14,2")
check(String(data: slashes, encoding: .utf8)!.contains("https://example.com/a/b"), "body: slashes are not escaped")

exit(failed ? 1 : 0)
'''
swiftc = shutil.which("swiftc")
if not swiftc:
    check("Swift compiler available (--require-swift)", not args.require_swift)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-feedback-") as tmp:
        t = Path(tmp)
        (t / "main.swift").write_text(DRIVER)
        exe = t / "drive"
        b = subprocess.run([swiftc, "-O", "-o", str(exe), str(APP / "FeedbackUploadCore.swift"), str(t / "main.swift")],
                           capture_output=True, text=True)
        check("FeedbackUploadCore.swift builds on the host", b.returncode == 0, b.stderr[-2000:])
        if b.returncode == 0:
            r = subprocess.run([str(exe), str(t)], capture_output=True, text=True)
            for line in r.stdout.splitlines():
                print(("     " + line) if line.startswith("ok") else line)
            check("FeedbackUploadCore: the words are the person's, the body is the six fields, the limits hold",
                  r.returncode == 0, r.stdout[-1500:] + r.stderr[-500:])

print("PASS: feedback" if ok else "FAILED: feedback")
sys.exit(0 if ok else 1)
