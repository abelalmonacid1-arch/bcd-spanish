#!/usr/bin/env python3
"""Check the MADEIRA_FEX_EC_BITMAP_CACHE switch, which caches PEB->EcCodeBitMap in the thread's frame on iOS ARM64EC.

Reads the FEX source the ARM64EC module is built from (build/src/fex-xtajit64) and needs a host C++
compiler; no Wine, FEX build or game.
"""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]

import sys
sys.path.insert(0, str(root / 'tests/host'))
import fex_chain

fex = fex_chain.source(root, 'ec')

MODULE = 'Source/Windows/ARM64EC/Module.cpp'

# The switch in ProcessInit, compiled on the host.
module = (fex / MODULE).read_text()
block = module[module.index('    static_assert(offsetof(__TEB, Peb) == 0x60'):]
block = block[:block.index('    LogMan::Msg::IFmt("FEX: ec-bitmap-cache-v1 madeira-bcd')]
switch = r'''
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
struct __PEB { char Pad[0x368]; void* EcCodeBitMap; };
struct __TEB { char Pad[0x60]; __PEB* Peb; };
static __PEB Peb;
static __TEB Teb;
static __TEB* IOSLoadTEB() { return &Teb; }
static uint32_t IosEcCodeBitMapCached = 7;
static uint64_t IosEcCodeBitMapValue = 7;
int main(int argc, char** argv) {
  Teb.Peb = &Peb;
  Peb.EcCodeBitMap = reinterpret_cast<void*>(std::strtoull(argv[1], nullptr, 0));
''' + block + r'''
  std::printf("%u %llu\n", IosEcCodeBitMapCached, (unsigned long long)IosEcCodeBitMapValue);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'switch.cpp'
    exe = Path(tmp) / 'switch'
    src.write_text(switch)
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++20', '-O1', '-Wall', '-Werror', str(src), '-o', str(exe)], check=True)
    for bitmap in (0x7fe00000, 0):
        for value, expect in ((None, '1'), ('0', '0'), ('1', '1'), ('', '1'), ('00', '1')):
            env = {k: v for k, v in os.environ.items() if k != 'MADEIRA_FEX_EC_BITMAP_CACHE'}
            if value is not None:
                env['MADEIRA_FEX_EC_BITMAP_CACHE'] = value
            got = subprocess.run([str(exe), str(bitmap)], env=env, capture_output=True, text=True, check=True).stdout.split()
            assert got == [expect if bitmap else '0', str(bitmap)], (bitmap, value, got)


print('EC bitmap cache: MADEIRA_FEX_EC_BITMAP_CACHE=0 or a null pointer keeps the walk')
