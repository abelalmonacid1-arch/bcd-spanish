#!/usr/bin/env python3
"""ucrtbase-x64math.dll: floor and sqrt as x64 code for x64 callers; no Wine runs.

Horizon Zero Dawn (build 492, 2026-10-10 20:41) makes 4-7.7 million x64->ARM64EC
calls a second, half of them to ucrtbase's floor and sqrt, whose native bodies
are one instruction each. The wine variant worktree build/src/wine-pe-ucrtbase-x64-math
(build/pins.txt) gives the exports floor, _o_floor, sqrt and _o_sqrt x64 bodies
(EXP+#<export>, a `#pragma makedep arm64ec_x64` source); the build ships the
result as ucrtbase-x64math.dll next to the untouched ucrtbase.dll; and
app/Madeira/WineProcessBridge.m links it as system32\\ucrtbase.dll only when the
game's settings have env.MADEIRA_UCRT_X64_MATH = 1.
"""
from pathlib import Path
import os
import struct
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
script = root / 'tools/verify-wine-ucrtbase-x64-math.py'
import importlib.util
spec = importlib.util.spec_from_file_location('ucrtx64', script)
ucrtx64 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ucrtx64)

# ---- the x18 patcher --------------------------------------------------------
native = (root / 'build/ntdll-unix/virtual_ios.c').read_text()


def function(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2] + '\n'


defines = native[native.index('#define X18_ROLE_NONE 0'):native.index('static int ios_insn_x18_role(uint32_t insn)')]
code = '#include <stdint.h>\n#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n' + defines
code += function(native, 'static int ios_insn_x18_role(uint32_t insn)')
bodies = []
for pad in (b'\0', b'\xcc', b'\x90'):
    floor_fn = ucrtx64.FLOOR_BYTES + pad * (16 - len(ucrtx64.FLOOR_BYTES))
    # the jmp's rel32 differs per build: test a few backward displacements
    for rel in (0xfffa5cd8, 0xfffa5cb8, 0xfff00000, 0xffffff00):
        sqrt_fn = ucrtx64.SQRT_BYTES + struct.pack('<I', rel)
        sqrt_fn += pad * (32 - len(sqrt_fn))
        bodies.append(floor_fn * 2 + sqrt_fn * 2)
blob = b''.join(bodies)
code += 'static const unsigned char blob[] = {' + ','.join(str(b) for b in blob) + '};\n'
code += r'''
int main( void )
{
    size_t i;
    for (i = 0; i + 4 <= sizeof(blob); i += 4)
    {
        uint32_t w;
        memcpy( &w, blob + i, 4 );
        if (ios_insn_x18_role( w ) != X18_ROLE_NONE) { fprintf( stderr, "word at %zu (0x%08x) looks like an x18 access\n", i, w ); return 1; }
    }
    puts( "PASS: no word of the x64 bodies looks like an x18 access to the x18 patcher" );
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='madeira-ucrt-x18-') as directory:
    folder = Path(directory)
    (folder / 'check.c').write_text(code)
    exe = folder / 'check'
    cc = os.environ.get('CC', 'cc')
    subprocess.run([cc, '-std=gnu11', '-Wall', '-Wno-unused-function', '-Wno-unused-const-variable',
                    '-Wno-tautological-compare', '-O1', str(folder / 'check.c'), '-o', str(exe)], check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True)
    print(out.stdout, end='')
    assert out.returncode == 0, out.stderr

# ---- the verifier on synthetic images ---------------------------------------------


def synth(bodies_x64):
    """A PE32+ image: .text 0x1000 (ARM64EC 0x1000-0x2000, X64 0x2000-0x3000),
    .rdata 0x3000 with exports, load config and CHPE code map."""
    img = bytearray(0x4000)
    struct.pack_into('<H', img, 0, 0x5a4d)
    struct.pack_into('<I', img, 0x3c, 0x80)
    pe = 0x80
    struct.pack_into('<IHH', img, pe, 0x4550, 0xa641, 2)
    struct.pack_into('<H', img, pe + 20, 240)   # SizeOfOptionalHeader
    opt = pe + 24
    struct.pack_into('<H', img, opt, 0x20b)
    struct.pack_into('<Q', img, opt + 24, 0x180000000)
    struct.pack_into('<I', img, opt + 56, 0x4000)   # SizeOfImage
    sec = opt + 240
    for k, (name, va, size) in enumerate(((b'.text', 0x1000, 0x2000), (b'.rdata', 0x3000, 0x1000))):
        s = sec + 40 * k
        img[s:s + 8] = name.ljust(8, b'\0')
        struct.pack_into('<IIII', img, s + 8, size, va, size, va)
    names = ['_o_floor', '_o_sqrt', 'floor', 'sqrt']
    rvas = {'floor': 0x2000, '_o_floor': 0x2010, 'sqrt': 0x2020, '_o_sqrt': 0x2040}
    for n, rva in rvas.items():
        body = ucrtx64.EXPORTS[n] if bodies_x64 else bytes.fromhex('488bc448895820555de9') + b'\0' * 4
        img[rva:rva + len(body)] = body
    e = 0x3000
    struct.pack_into('<IIIIIIIIII', img, e, 0, 0, 0, 0, 1, 4, 4, e + 0x40, e + 0x50, e + 0x60)
    for k, n in enumerate(names):
        struct.pack_into('<I', img, e + 0x40 + 4 * k, rvas[n])
        struct.pack_into('<I', img, e + 0x50 + 4 * k, e + 0x80 + 16 * k)
        struct.pack_into('<H', img, e + 0x60 + 2 * k, k)
        img[e + 0x80 + 16 * k:e + 0x80 + 16 * k + len(n)] = n.encode()
    struct.pack_into('<II', img, opt + 112, e, 0x100)               # export directory
    cfg = 0x3200
    struct.pack_into('<II', img, opt + 112 + 10 * 8, cfg, 0x140)    # load config
    struct.pack_into('<Q', img, cfg + 0xC8, 0x180000000 + 0x3400)    # CHPEMetadataPointer
    struct.pack_into('<III', img, 0x3400, 1, 0x3500, 2)              # version, CodeMap, count
    struct.pack_into('<IIII', img, 0x3500, 0x1000 | 1, 0x1000, 0x2000 | 2, 0x1000)
    return bytes(img)


with tempfile.TemporaryDirectory(prefix='madeira-ucrt-verify-') as directory:
    good = Path(directory) / 'good.dll'
    bad = Path(directory) / 'stock.dll'
    good.write_bytes(synth(True))
    bad.write_bytes(synth(False))
    r = subprocess.run([sys.executable, str(script), str(good)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run([sys.executable, str(script), str(bad)], capture_output=True, text=True)
    assert r.returncode != 0 and 'expected 660f3a0bc009c3' in r.stderr, r.stdout + r.stderr
print('PASS: the verifier accepts x64 bodies in an X64 range and refuses fast-forward sequences')
