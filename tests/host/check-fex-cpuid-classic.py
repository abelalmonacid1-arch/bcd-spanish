#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX CPUID opt-in: leaf 1 reports DE and PSE (round 626, agent G1 S7; Burnout Paradise AQY7NM, 7MSNGW); value 2 adds 1 GB pages.

FEX's Function_01h reports CPUID.1:EDX bits 2 (DE) and 3 (PSE) as 0, which no real x86 processor does; Burnout Paradise tests
bit 2 and stops with its own "CPU Error" box. The xtajit64 build (build/src/fex-xtajit64) reports
both as 1 when the process has MADEIRA_FEX_CPUID_CLASSIC=1 (exactly "1"), and changes nothing otherwise. Exactly "2" also reports
CPUID.80000001h:EDX bit 26 (1 GB pages): the three bits FEX's own project turned on for every program (FEX-Emu 9365e6240, on
Madeira's fork as e0f03c4e1); in BCD they stay opt-in.
"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + str(detail)[:1500]) if (detail and not cond) else ''))
    ok = ok and bool(cond)


CPUID = 'FEXCore/Source/Interface/Core/CPUID.cpp'
cpuid = root / 'build/src/fex-xtajit64' / CPUID
stock = root / 'FEX' / CPUID
HEAD = 'FEXCore::CPUID::FunctionResults CPUIDEmu::Function_01h(uint32_t Leaf) const {'


HEAD_EXT = 'FEXCore::CPUID::FunctionResults CPUIDEmu::Function_8000_0001h(uint32_t Leaf) const {'


def edx_of(text, head=HEAD):
    f = text[text.index(head):]
    f = f[:f.index('\n}\n')]
    e = f[f.index('  Res.edx = '):]
    return e[:e.index(';') + 1]


cxx = shutil.which('c++') or shutil.which('clang++')
before = stock.read_text()
once = cpuid.read_text()
helper = once[once.index('static uint32_t MadeiraCpuidClassic() {'):]
helper = helper[:helper.index('\n}\n') + 3]
harness = r'''
#include <cstdint>
#include <cstdio>
#include <cstdlib>
static int g_logs;
namespace LogMan { namespace Msg { template <typename... A> void IFmt(const char*, A...) { g_logs++; } } }
''' + helper + r'''
struct R { uint32_t edx; };
static const uint32_t SUPPORTS_RDTSCP = 1;
static struct { struct { uint32_t Supports3DNow; } HostFeatures; } g_ctx, *CTX = &g_ctx;
static uint32_t old_edx() { R Res {}; ''' + edx_of(before) + r''' return Res.edx; }
static uint32_t new_edx() { R Res {}; ''' + edx_of(once) + r''' return Res.edx; }
static uint32_t old_ext() { R Res {}; ''' + edx_of(before, HEAD_EXT) + r''' return Res.edx; }
static uint32_t new_ext() { R Res {}; ''' + edx_of(once, HEAD_EXT) + r''' return Res.edx; }
int main() {
  uint32_t a = new_edx(), b = new_edx(), x = new_ext(), y = new_ext();
  printf("%08x %08x %08x %d %08x %08x %08x\n", old_edx(), a, b, g_logs, old_ext(), x, y);
  return 0;
}
'''
if cxx:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 't.cpp'
        src.write_text(harness)
        exe = Path(tmp) / 't'
        r = subprocess.run([cxx, '-std=c++20', '-O1', '-Wall', '-Werror', '-o', str(exe), str(src)], capture_output=True, text=True)
        check('the helper and both EDX expressions compile on the host', r.returncode == 0, r.stderr[-2000:])
        if r.returncode == 0:
            env0 = {k: v for k, v in os.environ.items() if k != 'MADEIRA_FEX_CPUID_CLASSIC'}
            for value in (None, '', '0', 'yes', '11', '1 ', '3', '22', '2 ', '1', '2'):
                env = dict(env0)
                if value is not None:
                    env['MADEIRA_FEX_CPUID_CLASSIC'] = value
                out = subprocess.run([str(exe)], capture_output=True, text=True, env=env).stdout.split()
                old, n1, n2, logs = int(out[0], 16), int(out[1], 16), int(out[2], 16), int(out[3])
                xold, x1, x2 = int(out[4], 16), int(out[5], 16), int(out[6], 16)
                if value == '1':
                    check('key "1": leaf 1 EDX is the FEX submodule value with DE and PSE set (0x%08x -> 0x%08x), leaf 0x80000001 as in the FEX submodule, one log line' % (old, n1),
                          n1 == n2 == old | 0xC and old & 0xC == 0 and x1 == x2 == xold and logs == 1, out)
                elif value == '2':
                    check('key "2": leaf 1 as for "1", and leaf 0x80000001 EDX with 1 GB pages set (0x%08x -> 0x%08x), one log line' % (xold, x1),
                          n1 == n2 == old | 0xC and x1 == x2 == xold | (1 << 26) and xold & (1 << 26) == 0 and logs == 1, out)
                else:
                    check('key %s: both leaves bit for bit the FEX submodule values (0x%08x, 0x%08x), no log line' % ('unset' if value is None else repr(value), old, xold),
                          n1 == n2 == old and x1 == x2 == xold and logs == 0, out)
else:
    print('skip the host run: no c++ compiler')
print('PASS: FEX CPUID classic bits' if ok else 'FAILED: FEX CPUID classic bits')
sys.exit(0 if ok else 1)
