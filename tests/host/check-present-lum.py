#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The texel conversion of present-lum = 1 (bcd.cfg) in madeira_d3d12.c, compiled on the host: BGRA8 comes out as RGB, a half-float 1.0 is
tone-mapped to a grey, a NaN half is reported, and the texel sizes are right.
"""
from pathlib import Path
import os, subprocess, tempfile

root = Path(__file__).resolve().parents[2]
src = (root / 'madeira-d3d12/src/pe/madeira_d3d12.c').read_text()
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + str(detail)) if (detail and not cond) else ''))
    ok = ok and bool(cond)


# The texel conversion, compiled on the host.
a = src.index('static float mad_h2f(UINT16 h) {')
b = src.index('static UINT mad_pf_texel_bytes(UINT pf) {')
b = src.index('\n}\n', b) + 3
harness = r'''
#include <math.h>
#include <stdio.h>
#include <string.h>
typedef unsigned int UINT; typedef unsigned int UINT32; typedef unsigned short UINT16;
''' + src[a:b] + r'''
int main(void)
{
    unsigned char o[3]; int r;
    const unsigned char black[4] = { 0, 0, 0, 0 }, bgra[4] = { 0x10, 0x20, 0x30, 0xff };
    const UINT16 one[4] = { 0x3c00, 0x3c00, 0x3c00, 0x3c00 }, nanh[4] = { 0x7e00, 0x3c00, 0x3c00, 0x3c00 };
    r = mad_texel_rgb(black, 70, mad_pf_texel_bytes(70), 0, 1, o, 0); printf("rgba8-black %d %u %u %u\n", r, o[0], o[1], o[2]);
    r = mad_texel_rgb(bgra, 80, mad_pf_texel_bytes(80), 0, 1, o, 0); printf("bgra8 %d %u %u %u\n", r, o[0], o[1], o[2]);
    r = mad_texel_rgb((const unsigned char *)one, 115, mad_pf_texel_bytes(115), 0, 1, o, 0); printf("rgba16f-one %d %u %u %u\n", r, o[0], o[1], o[2]);
    r = mad_texel_rgb((const unsigned char *)nanh, 115, mad_pf_texel_bytes(115), 0, 1, o, 0); printf("rgba16f-nan %d %u %u %u\n", r, o[0], o[1], o[2]);
    printf("bytes %u %u %u\n", mad_pf_texel_bytes(70), mad_pf_texel_bytes(80), mad_pf_texel_bytes(115));
    return 0;
}
'''
with tempfile.TemporaryDirectory() as t:
    c = Path(t) / 't.c'
    c.write_text(harness)
    exe = Path(t) / 't'
    cc = subprocess.run([os.environ.get('CC', 'cc'), '-O1', '-Wall', '-Wno-unused-function', '-o', str(exe), str(c), '-lm'], capture_output=True, text=True)
    check('the texel conversion compiles on the host (-Wall)', cc.returncode == 0 and 'warning' not in cc.stderr, cc.stderr[-1500:])
    if cc.returncode == 0:
        out = dict((l.split(' ', 1)[0], l.split(' ', 1)[1]) for l in subprocess.run([str(exe)], capture_output=True, text=True).stdout.splitlines())
        one = [int(x) for x in out['rgba16f-one'].split()]
        check('black is (0,0,0), BGRA8 comes out as RGB, the texel sizes are 4, 4 and 8',
              out['rgba8-black'] == '0 0 0 0' and out['bgra8'] == '0 48 32 16' and out['bytes'] == '4 4 8', out)
        check('a half-float 1.0 is tone-mapped to one mid-light grey; a NaN half is reported (magenta, return 1)',
              one[0] == 0 and one[1] == one[2] == one[3] and 150 < one[1] < 220 and out['rgba16f-nan'] == '1 255 0 255', out)

print('PASS: present-lum' if ok else 'FAIL: present-lum')
raise SystemExit(0 if ok else 1)
