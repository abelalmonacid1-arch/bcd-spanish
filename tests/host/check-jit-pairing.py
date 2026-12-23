#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""In-app pairing for Built-in StikJIT (iOS 27), on the host."""
from pathlib import Path
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
crate = root / 'build/rppairing-ios'
failures = 0


def require(condition, label):
    global failures
    print(('PASS: ' if condition else 'FAIL: ') + label)
    if not condition:
        failures += 1


# ------------------------------------------------------------------ the C interface

cargo = shutil.which('cargo')
if cargo:
    run = subprocess.run([cargo, 'test', '--locked', '--quiet'], cwd=crate, capture_output=True, text=True, timeout=900)
    require(run.returncode == 0, 'cargo test: the pairing library\'s host tests pass')
    if run.returncode:
        sys.stdout.write((run.stdout + run.stderr)[-4000:])
else:
    print('SKIP: cargo not on PATH, library tests not run')

if failures:
    print(f'check-jit-pairing: {failures} FAILED')
    sys.exit(1)
print('check-jit-pairing: PASS')
