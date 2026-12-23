# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs a Windows program under the Wine of tests/host/wine/Dockerfile (arm64 Linux with FEX: x86-64 and ARM64EC code)."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def workdir(prefix):
    """A temporary folder the container can see (Docker's machine shares the home folder, not the system's temporary one)."""
    (ROOT / 'build/obj').mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix=prefix, dir=ROOT / 'build/obj')


def run(work, *args):
    """(exit code, standard output, standard error) of `wine args...` in the folder `work`, in a new prefix."""
    r = subprocess.run(['docker', 'run', '--rm', '-v', '%s:/work' % work, '-w', '/work', '-e', 'WINEDEBUG=-all',
                        '-e', 'WINEDLLOVERRIDES=mscoree,mshtml=', 'bcd-host-wine', 'wine', *args],
                       capture_output=True, text=True, errors='replace', timeout=600)
    return r.returncode, r.stdout.replace('\r', ''), r.stderr.replace('\r', '')
