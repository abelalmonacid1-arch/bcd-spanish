#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""MIDI music (round 603): the driver side (build/ntdll-unix/bcd_midi_ios.c, bcd_midi_ios.h).

No Wine runs and no sound plays; tests/host/check-midi-synth.py plays the real synthesizer. Part A runs
tools/fetch-soundfont.sh against local files. Part B compiles the driver on this Mac against a synthesizer that only records what it is told
(ASan, UBSan, and a ThreadSanitizer run) and sends it winmm's messages in mmdevapi's argument blocks, 64-bit and 32-bit (a guest
window built from a heap block): open and its notification, running status, program changes, system exclusive with prepare and
unprepare, volume, reset, close, two handles, a failing engine, the input and auxiliary counts (0, never the error code), the
notify thread's wait and its end.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
NT = R / "build/ntdll-unix"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + ("" if cond or not detail else "\n     " + str(detail)))
    ok &= bool(cond)


def read(p):
    return Path(p).read_text(encoding="utf-8")


# ------------------------------------------------------------------------------ Part A: the fetch script


fetch = read(R / "tools/fetch-soundfont.sh")
sha = re.search(r"^SHA256=([0-9a-f]{64})$", fetch, re.M).group(1)


# the fetch script: a wrong file is never installed, a missing network is a warning not a failure
with tempfile.TemporaryDirectory(prefix="fetch-soundfont-") as tmp:
    t = Path(tmp)
    (t / "wrong.sf2").write_bytes(b"RIFF" + b"x" * 5969784)   # the right size, the wrong bytes
    env = dict(os.environ, BCD_SOUNDFONT_CACHE=str(t / "cache"), BCD_SOUNDFONT_URLS=f"file://{t}/wrong.sf2 file://{t}/missing.sf2")
    r = subprocess.run(["bash", str(R / "tools/fetch-soundfont.sh"), str(t / "dest")], capture_output=True, text=True, env=env)
    check("a file with the wrong bytes is refused and nothing is installed (exit 0, a warning)",
          r.returncode == 0 and not (t / "dest/TimGM6mb.sf2").exists() and not (t / "cache/TimGM6mb.sf2").exists() and "::warning::" in r.stdout, r.stdout + r.stderr)
    bank = R / "app/Madeira/soundfont/TimGM6mb.sf2"
    if bank.exists() and hashlib.sha256(bank.read_bytes()).hexdigest() == sha:
        env["BCD_SOUNDFONT_URLS"] = f"file://{t}/wrong.sf2 file://{bank}"
        r = subprocess.run(["bash", str(R / "tools/fetch-soundfont.sh"), str(t / "dest2")], capture_output=True, text=True, env=env)
        check("the first source is wrong, the second right: the right file is installed and cached",
              r.returncode == 0 and (t / "dest2/TimGM6mb.sf2").read_bytes() == bank.read_bytes() and (t / "cache/TimGM6mb.sf2").exists(), r.stdout + r.stderr)
        r = subprocess.run(["bash", str(R / "tools/fetch-soundfont.sh"), str(t / "dest3")], capture_output=True, text=True,
                           env=dict(os.environ, BCD_SOUNDFONT_CACHE=str(t / "cache"), BCD_SOUNDFONT_URLS="file:///nowhere"))
        check("with the cache filled no source is needed", r.returncode == 0 and (t / "dest3/TimGM6mb.sf2").exists() and "from the cache" in r.stdout, r.stdout)
    else:
        print("note: no bank at app/Madeira/soundfont/TimGM6mb.sf2 here; the good-file cases of the fetch script were not run")

# ------------------------------------------------------------------------------ Part B: the driver, compiled and run
cc = shutil.which("cc") or shutil.which("clang")
if not cc:
    check("a C compiler is here", False)
else:
    with tempfile.TemporaryDirectory(prefix="midi-driver-") as tmp:
        t = Path(tmp)
        src = [str(R / "tests/host/midi_driver_host.c"), str(NT / "bcd_midi_ios.c")]
        for label, flags in (("AddressSanitizer + UBSan", ["-fsanitize=address,undefined", "-O1", "-g"]), ("ThreadSanitizer", ["-fsanitize=thread", "-O2"])):
            exe = t / ("host-" + label.split()[0].lower())
            r = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror"] + flags + ["-o", str(exe)] + src + ["-lpthread"], capture_output=True, text=True)
            check(f"the driver compiles on this Mac with -Wall -Wextra -Werror ({label})", r.returncode == 0, (r.stderr or r.stdout)[-2500:])
            if r.returncode:
                continue
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
            lines = [l for l in r.stdout.split("\n") if l.strip()]
            print("\n".join("     " + l for l in lines if l.startswith("FAIL") or l.startswith("   ") or "checks," in l))
            check(f"the driver holds under winmm's messages, 64-bit and 32-bit ({label})", r.returncode == 0 and "0 failed" in r.stdout, (r.stdout + r.stderr)[-2500:])

print("PASS: MIDI driver" if ok else "FAIL: MIDI driver")
sys.exit(0 if ok else 1)
