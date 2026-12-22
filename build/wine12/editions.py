#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Keep the old Win64 API surface without changing RC2's x86 exports.
Modified by BCD 2026-12-22."""
from pathlib import Path
import sys

from prepare import require

CRT = ('msvcp70', 'msvcp71', 'msvcr70', 'msvcr71', 'msvcrt20', 'msvcrt40')


def write_changed(path, text):
    if not path.exists() or path.read_text() != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def win64_exports(build, source):
    # Upstream RC2 no longer declares the old Win64 symbols. The ARM64EC
    # builds of the old CRTs link the Win64 export lists of the
    # wine-pe-win64-crt variant (build/pins.txt), copied under bcd-abi/.
    require(build.name == 'build-arm64ec' and (build.parent / 'VERSION').is_file(), 'Wrong target')
    specdir = build / 'bcd-abi'
    require(specdir.resolve() == specdir, 'Unexpected ABI directory link')
    recipe = build / 'Makefile.bcd-asf'
    text = recipe.read_text()
    for name in CRT:
        file = 'dlls/' + name + '/' + name + '.spec'
        spec = (source / file).read_text()
        write_changed(specdir / file, spec)
        require(text.count('../' + file) >= 2, 'Missing export description for ' + name)
        text = text.replace('../' + file, 'bcd-abi/' + file)
    write_changed(recipe, text)


if __name__ == '__main__':
    require(sys.argv[1] == 'win64', 'Usage: editions.py win64 BUILD SOURCE')
    win64_exports(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
