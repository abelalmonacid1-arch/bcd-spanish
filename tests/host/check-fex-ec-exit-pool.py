#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Check ExitFunctionECJitPool, the lean JIT exit with a hint for targets that are already pool addresses (round 670, engine
review I10; opt-in MADEIRA_FEX_EC_EXIT_POOL=1).

The change is in the ARM64EC module's source, build/src/fex-xtajit64 (tools/src.sh fex-xtajit64); the FEX submodule (bcd/main,
or FEX_SRC) is the same source without it. Needs both and a host C++ compiler; no Wine, FEX build or game.
"""
from pathlib import Path
import importlib.util
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
fex = Path(os.environ.get('FEX_SRC') or (root / 'FEX'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CORE_STATE = 'FEXCore/include/FEXCore/Core/CoreState.h'
ASM = 'Source/Windows/ARM64EC/Module.S'
MODULE = 'Source/Windows/ARM64EC/Module.cpp'
FILES = (CORE_STATE, ASM, MODULE)
if not (fex / MODULE).exists():
    sys.exit('FAIL: the FEX submodule (or FEX_SRC) has no ' + MODULE)
ec = Path(subprocess.run(['bash', str(root / 'tools/src.sh'), 'fex-xtajit64'], check=True, capture_output=True,
                         text=True).stdout.strip().splitlines()[-1])
before = {CORE_STATE: (fex / CORE_STATE).read_text()}
patched = {rel: (ec / rel).read_text() for rel in FILES}

asm = patched[ASM]
DEFINES = dict((m.group(1), int(m.group(2), 0)) for m in re.finditer(r'#define (IOS_FRAME_\w+) (\w+)', asm))

# 1. The frame layout, compiled on the host.
FIELDS = ('State', 'State.rip', 'SuspendDoorbell', 'Pointers', 'Pointers.ExitFunctionEC', 'IosEcCodeBitMap', 'IosCpuArea',
          'IosXpCallCount', 'IosAliasHint', 'x87_exact_int', 'x87_exact_valid')
layout = r'''
#include <FEXCore/Core/CoreState.h>
#include <cstdio>
using Frame = FEXCore::Core::CpuStateFrame;
int main() {
''' + ''.join(f'  std::printf("%zu\\n", offsetof(Frame, {f}));\n' for f in FIELDS) + r'''
  std::printf("%zu\n", sizeof(Frame));
#ifdef NEW_FIELD
  std::printf("%zu\n", offsetof(Frame, IosAliasPoolHint));
#endif
}
'''
results = {}
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    for label, text, extra in (('old', before[CORE_STATE], []), ('new', patched[CORE_STATE], ['-DNEW_FIELD'])):
        inc = tmp / label / 'FEXCore/Core'
        inc.mkdir(parents=True)
        (inc / 'CoreState.h').write_text(text)
        (tmp / f'{label}.cpp').write_text(layout)
        subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++20', '-w', '-DARCHITECTURE_arm64ec', '-DFEX_IOS_HOST=1', *extra,
                        '-I', str(tmp / label), '-I', str(fex / 'FEXCore/include'), '-I', str(fex / 'FEXHeaderUtils'),
                        '-I', str(fex / 'External/fmt/include'), str(tmp / f'{label}.cpp'), '-o', str(tmp / label / 'run')], check=True)
        results[label] = [int(x) for x in subprocess.run([str(tmp / label / 'run')], capture_output=True, text=True,
                                                         check=True).stdout.split()]
assert results['old'] == results['new'][:len(FIELDS) + 1], 'a field moved or the frame grew'
offsets = dict(zip(FIELDS, results['new']))
frame_pool_offset = results['new'][-1]
assert frame_pool_offset == offsets['IosAliasHint'] + 8 == DEFINES['IOS_FRAME_ALIAS_POOL_HINT'], frame_pool_offset

# 2. Both stubs from the same states.
emu = load('fexstub_emu', root / 'tests/host/fexstub_emu.py')
engine = None if emu.Uc is not None else 'mini'
TEXT, DATA, FRAME, CPUAREA, TEB, TSD, STACK, JIT, NATIVE = (emu.TEXT, emu.DATA, emu.FRAME, emu.CPUAREA, emu.TEB, emu.TSD,
                                                            emu.STACK, emu.JIT, emu.NATIVE)
if not shutil.which(os.environ.get('CLANG', 'clang')):
    sys.exit('FAIL: no clang to assemble Module.S for AArch64')
code, _, symbols, data_at = emu.link(emu.assemble(asm))
for name in ('IosXpFex', 'IosAliasEntries', 'IosAliasCount', 'IosAliasLast', 'X64ReturnInstr'):
    assert name in data_at, name
D = DEFINES
ENTRIES = [(0x7ff000000000, JIT, 0x10000), (0x7ff100000000, JIT + 0x100000, 0x10000), (0x7ff200000000, JIT + 0x200000, 0x10000)]
POOL_HINT = D['IOS_FRAME_ALIAS_POOL_HINT']
emulated = 0


def entry_addr(i):
    return data_at['IosAliasEntries'] + 32 * i


def make_state(target, sp, entries=ENTRIES, pe_hint=None, pool_hint=None, doorbell=0, kind='entry'):
    mem = {DATA: bytearray(0x100000), FRAME: bytearray(0x2000), CPUAREA: bytearray(0x1000), TEB: bytearray(0x2000),
           TSD: bytearray(0x1000), STACK: bytearray(0x10000), JIT: bytearray(0x400000), NATIVE: bytearray(0x10000)}
    put = lambda base, off, fmt, value: struct.pack_into(fmt, mem[base], off, value)
    put(DATA, data_at['X64ReturnInstr'] - DATA, '<Q', 0x14000beef)
    for i, (pe, jit_base, size) in enumerate(entries):
        struct.pack_into('<QQQQ', mem[DATA], data_at['IosAliasEntries'] - DATA + 32 * i, pe, jit_base, size, 0)
    put(DATA, data_at['IosAliasCount'] - DATA, '<I', len(entries))
    if pe_hint is not None:
        put(FRAME, D['IOS_FRAME_ALIAS_HINT'], '<Q', entry_addr(pe_hint))
    if pool_hint is not None:
        put(FRAME, POOL_HINT, '<Q', entry_addr(pool_hint))
    put(FRAME, D['IOS_FRAME_CPU_AREA'], '<Q', CPUAREA)
    put(FRAME, D['IOS_FRAME_SUSPEND_DOORBELL'], '<I', doorbell)
    put(CPUAREA, 0, '<B', 1)
    put(CPUAREA, 0x20, '<Q', FRAME + D['IOS_FRAME_SUSPEND_DOORBELL'])
    put(TEB, 0x1788, '<Q', CPUAREA)
    put(TSD, 0x898, '<Q', TEB)
    put(STACK, sp - STACK, '<Q', 0x140001234)
    native = next((jb + target - pe for pe, jb, size in entries if size and pe <= target < pe + size), target)
    base = NATIVE if native >= NATIVE else JIT
    word = 0xd63f0200 if kind == 'exit-thunk' else 0x800
    struct.pack_into('<I', mem[base], native - 4 - base, word)
    regs = [0x5000 + r for r in range(31)]
    regs[28], regs[9] = FRAME, target
    stop = native if kind == 'exit-thunk' else native + 0x800
    return {'mem': mem, 'regs': regs, 'sp': sp}, {stop, symbols['ExitFunctionSuspendPoint']}


def run(entry, state, stops):
    return emu.run(code, b'', entry, state, stops, engine=engine)


def frame_word(result, off):
    return struct.unpack_from('<Q', result[3][FRAME], off)[0]


def compare(target, sp, **kw):
    """ExitFunctionECJit and ExitFunctionECJitPool from one state: the same end but for the pool hint (and x4 where the tail
    leaves it). Returns (lean, pool) results."""
    global emulated
    state, stops = make_state(target, sp, **kw)
    a = run(symbols['ExitFunctionECJit'], state, stops)
    b = run(symbols['ExitFunctionECJitPool'], state, stops)
    pc_a, regs_a, nzcv_a, mem_a, _ = a
    pc_b, regs_b, nzcv_b, mem_b, _ = b
    assert pc_a == pc_b, (hex(pc_a), hex(pc_b))
    skip = {4} if kw.get('kind') == 'exit-thunk' else set()
    if pc_a == symbols['ExitFunctionSuspendPoint']:
        skip = {4, 16, 17, 23}
    else:
        assert nzcv_a == nzcv_b
    assert [r for i, r in enumerate(regs_a) if i not in skip] == [r for i, r in enumerate(regs_b) if i not in skip], \
        [(i, hex(x), hex(y)) for i, (x, y) in enumerate(zip(regs_a, regs_b)) if x != y and i not in skip]
    for base in mem_a:
        x, y = bytearray(mem_a[base]), bytearray(mem_b[base])
        if base == FRAME:
            x[POOL_HINT:POOL_HINT + 8] = y[POOL_HINT:POOL_HINT + 8] = bytes(8)
        assert x == y, f'memory at {base:#x} differs'
    assert mem_b[CPUAREA][0] == 0, 'InSimulation must be cleared'
    emulated += 1
    return a, b


ALIGNED, MISALIGNED = STACK + 0x8008, STACK + 0x8000
HINTS = [None, 0, 1, 2]
# PE targets: the pool stub translates exactly as ExitFunctionECJit, whatever the hints, and never writes the pool hint.
for target in (0x7ff000001000, 0x7ff100004560, 0x7ff20000fff0):
    hit = next(i for i, (pe, jb, size) in enumerate(ENTRIES) if pe <= target < pe + size)
    for sp in (ALIGNED, MISALIGNED):
        for pe_hint in HINTS:
            for pool_hint in HINTS:
                a, b = compare(target, sp, pe_hint=pe_hint, pool_hint=pool_hint)
                assert b[1][9] == ENTRIES[hit][1] + target - ENTRIES[hit][0], 'translated target'
                assert frame_word(b, D['IOS_FRAME_ALIAS_HINT']) == entry_addr(hit), 'the PE hit is recorded'
                assert frame_word(b, POOL_HINT) == (0 if pool_hint is None else entry_addr(pool_hint)), 'pool hint untouched'
        compare(target, sp, kind='exit-thunk', pe_hint=1, pool_hint=0)
# Targets already inside a pool copy: no translation; the pool walk records the entry; with it the walks are skipped.
for i, (pe, jb, size) in enumerate(ENTRIES):
    for off in (0x40, 0x804, size - 0x10):   # (the word before the target is read: not the first byte of the region)
        target = jb + off
        for sp in (ALIGNED, MISALIGNED):
            for pe_hint in HINTS:
                a, b = compare(target, sp, pe_hint=pe_hint)
                assert b[1][9] == target, 'a pool address is not translated'
                assert frame_word(b, POOL_HINT) == entry_addr(i), 'the pool walk records the entry'
                assert frame_word(b, D['IOS_FRAME_ALIAS_HINT']) == (0 if pe_hint is None else entry_addr(pe_hint)), \
                    'the PE hint is never taken away'
                for pool_hint in HINTS[1:]:
                    a2, b2 = compare(target, sp, pe_hint=pe_hint, pool_hint=pool_hint)
                    assert frame_word(b2, POOL_HINT) == entry_addr(i)
                    if pool_hint == i:
                        assert b2[4] < a2[4] and b2[4] < b[4], ('the pool hint skips the walks', a2[4], b[4], b2[4])
            compare(target, sp, kind='exit-thunk', pool_hint=i)
# A retired entry under the pool hint misses; the walk finds the live copy.
retired = [(0x7ff000000000, JIT, 0), ENTRIES[1], ENTRIES[2]]
a, b = compare(JIT + 0x100040, ALIGNED, entries=retired, pool_hint=0)
assert frame_word(b, POOL_HINT) == entry_addr(1)
a, b = compare(JIT + 0x40, ALIGNED, entries=retired, pool_hint=0)
assert b[1][9] == JIT + 0x40 and frame_word(b, POOL_HINT) == entry_addr(0), 'a retired copy is no pool hit'
# The first byte past a copy belongs to the copy right after it.
adjacent = ENTRIES + [(0x7ff300000000, JIT + 0x110000, 0x10000)]
for hint in (None, 1):
    a, b = compare(JIT + 0x110000, ALIGNED, entries=adjacent, pool_hint=hint)
    assert frame_word(b, POOL_HINT) == entry_addr(3), hex(frame_word(b, POOL_HINT))
# The same with the neighbour registered first (older): the walk meets the copy that ENDS at the target before the one that
# starts there, so a walk that took the end as inside would pick the wrong entry.
older = [(0x7ff300000000, JIT + 0x110000, 0x10000)] + ENTRIES
for hint in (None, 2):
    a, b = compare(JIT + 0x110000, ALIGNED, entries=older, pool_hint=hint)
    assert frame_word(b, POOL_HINT) == entry_addr(0), hex(frame_word(b, POOL_HINT))
# A target in neither kind of range goes on unchanged, as before, and leaves the pool hint as it was.
for hint in (None, 2):
    a, b = compare(NATIVE + 0x1000, ALIGNED, pool_hint=hint)
    assert b[1][9] == NATIVE + 0x1000 and frame_word(b, POOL_HINT) == (0 if hint is None else entry_addr(2))
compare(NATIVE + 0x1000, ALIGNED, entries=[], kind='exit-thunk')
# The doorbell: the suspend point, the target untouched.
a, b = compare(JIT + 0x40, ALIGNED, doorbell=1, pool_hint=0)
assert b[0] == symbols['ExitFunctionSuspendPoint'] and b[1][9] == JIT + 0x40


# Counting: 130 calls, alike.
def calls(entry, n):
    state, stops = make_state(JIT + 0x100040, ALIGNED)
    mem = state['mem']
    for i in range(n):
        target = JIT + 0x100040 + 16 * i
        struct.pack_into('<I', mem[JIT], 0x100000 + 0x40 + 16 * i - 4, 0x800)
        regs = list(state['regs'])
        regs[9] = target
        _, _, _, mem, _ = emu.run(code, b'', entry, {'mem': mem, 'regs': regs, 'sp': ALIGNED}, {target + 0x800}, engine=engine)
        struct.pack_into('<Q', mem[STACK], ALIGNED - STACK, 0x140001234)
        mem[CPUAREA][0] = 1
    fex_counters = mem[DATA][data_at['IosXpFex'] - DATA:data_at['IosXpFex'] - DATA + 4496 * 8]
    return bytes(fex_counters), struct.unpack_from('<Q', mem[FRAME], D['IOS_FRAME_XP_COUNT'])[0]


assert calls(symbols['ExitFunctionECJit'], 130) == calls(symbols['ExitFunctionECJitPool'], 130)

# 3. The frontend.
module = patched[MODULE]
block = module[module.index('    const char* LeanOpt = getenv("MADEIRA_FEX_EC_EXIT_LEAN");'):]
block = block[:block.index('    LogMan::Msg::IFmt("FEX: ec-exit-pool-v1 madeira-bcd')]
block = block.replace('    LogMan::Msg::IFmt("FEX: ec-exit-lean-v1 madeira-bcd enabled={} afp={}", IosEcExitLean != 0, HostFeatures.SupportsAFP);\n', '')
switch = r'''
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
struct { bool SupportsAFP; } HostFeatures;
static uint32_t IosEcExitLean = 7;
int main(int argc, char** argv) {
  HostFeatures.SupportsAFP = argv[1][0] == '1';
''' + block + r'''
  std::printf("%u\n", IosEcExitLean);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    src, exe = Path(tmp) / 'switch.cpp', Path(tmp) / 'switch'
    src.write_text(switch)
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++20', '-O1', '-Wall', '-Werror', str(src), '-o', str(exe)], check=True)
    for afp in ('0', '1'):
        for lean in (None, '0', '1'):
            for value in (None, '1', '0', '', '11', '2', ' 1'):
                env = {k: v for k, v in os.environ.items() if k not in ('MADEIRA_FEX_EC_EXIT_LEAN', 'MADEIRA_FEX_EC_EXIT_POOL')}
                if lean is not None:
                    env['MADEIRA_FEX_EC_EXIT_LEAN'] = lean
                if value is not None:
                    env['MADEIRA_FEX_EC_EXIT_POOL'] = value
                got = subprocess.run([str(exe), afp], env=env, capture_output=True, text=True, check=True).stdout.strip()
                lean_on = afp == '0' and lean != '0'
                expect = '0' if not lean_on else ('2' if value == '1' else '1')
                assert got == expect, (afp, lean, value, got)


print(f'pool-target exit hint: frame offset '
      f'{frame_pool_offset} (no field moved) checked; {emulated} states run through ExitFunctionECJit and ExitFunctionECJitPool agree '
      f'({"unicorn" if engine is None else "a64mini"}), 130 calls counted alike; only with the lean exit and '
      f'MADEIRA_FEX_EC_EXIT_POOL=1')
