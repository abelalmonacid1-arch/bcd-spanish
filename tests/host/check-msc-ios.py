#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Check the converter header, Apple iOS image and service API together."""
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
version = '4.0 beta 4'
library = ROOT / 'app/Madeira/d3d12/libmetalirconverter.dylib'
subprocess.run(['bash', ROOT / 'build/madeira-d3d12/deps.sh'], check=True)
if os.uname().sysname == 'Darwin':
    build = subprocess.check_output(['xcrun', 'vtool', '-show-build', library], text=True)
    assert re.search(r'platform\s+IOS\b', build)
    assert subprocess.check_output(['xcrun', 'lipo', '-archs', library], text=True).strip() == 'arm64'
    api = (ROOT / 'madeira-d3d12/src/unix/madeira_ir_unix.mm').read_text().split('struct IRFns {')[0]
    required = {'_' + name for name in re.findall(r'X\((IR\w+)\)', api)}
    exports = set(subprocess.check_output(['xcrun', 'nm', '-gUj', library], text=True).splitlines())
    assert len(required) >= 41 and required <= exports, required - exports
    print('iOS arm64 converter entry points:', len(required))
print('PASS Metal Shader Converter', version)
