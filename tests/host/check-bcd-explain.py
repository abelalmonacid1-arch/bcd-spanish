#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""In-app "What does this mean?" (Porthole port, item 15; app/Madeira/BCDExplain.swift). No iPhone."""
from pathlib import Path
import json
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


# Messages the app shows, each with the id of the entry that has to answer it.
messages = {
    "jit-needed": "JIT has to be enabled before a game can start.",
    "jit-then-play": "JIT is now enabled, but the game didn't start. Tap Play once more.",
    "one-session": "Another session is still running.",
    "desktop-running": "Windows is still running. On Home, choose Open under Windows desktop to return to it, or Stop before starting a game.",
    "memory-limit": "This install lacks the increased memory limit",
    "drive-missing": "The external drive is not connected. Plug it in, then try again.",
    "steam-signin": "Steam no longer accepts your sign-in. Sign out of Steam in Settings, then sign in again.",
    "free-space": "Not enough free space: ",
    "command-line": "The program path or its launch arguments are longer than BCD allows.",
}

swiftc = shutil.which("swiftc")
if not swiftc:
    check("swiftc for the behaviour checks", "--require-swift" not in sys.argv)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-explain-") as tmp:
        main = Path(tmp) / "main.swift"
        cases = "\n".join(f'expect(BCDExplain.explanation(for: {json.dumps(t)})?.id == "{i}", "{i}")' for i, t in messages.items())
        main.write_text("import Foundation\nvar fails = 0\nfunc expect(_ ok: Bool, _ what: String) { print((ok ? \"ok   \" : \"FAIL \") + what); if !ok { fails += 1 } }\n"
                        + cases + "\n"
                        + 'expect(BCDExplain.explanation(for: "Saving the library failed: disk") == nil, "a message without an entry gets nothing")\n'
                        + 'expect(BCDExplain.explanation(for: nil) == nil && BCDExplain.explanation(for: "") == nil, "no message, nothing")\n'
                        + 'expect(Set(BCDExplain.entries.map { $0.explanation.id }).count == BCDExplain.entries.count, "ids are unique")\n'
                        + 'expect(BCDExplain.entries.allSatisfy { $0.match == $0.match.lowercased() && !$0.explanation.text.isEmpty }, "pieces are lower case, texts not empty")\n'
                        + "exit(fails == 0 ? 0 : 1)\n")
        exe = Path(tmp) / "run"
        r = subprocess.run([swiftc, "-o", str(exe), str(APP / "BCDExplain.swift"), str(main)], capture_output=True, text=True)
        if check("BCDExplain.swift compiles alone on the host (Foundation only)", r.returncode == 0, (r.stderr or r.stdout)[-2000:]):
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            print(r.stdout.rstrip())
            check("each message finds its explanation, and only those do", r.returncode == 0)


print("FAILED: in-app explanations" if failures else "PASS: in-app explanations")
sys.exit(1 if failures else 0)
