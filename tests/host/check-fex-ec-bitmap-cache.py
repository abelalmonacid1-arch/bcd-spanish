#!/usr/bin/env python3
"""Check the iOS ARM64EC change that caches PEB->EcCodeBitMap in the thread's frame.

Reads the FEX source the ARM64EC module is built from (build/src/fex-xtajit64) and needs a host C++
compiler; no Wine, FEX build or game.
1. Partial evaluation of Dispatcher::EmitDispatcher: with IosEcCodeBitMapCached
   0 (the kill switch, or no pointer at ProcessInit) the loop top's EC code
   check is the TPIDRRO_EL0 -> TEB -> PEB walk; switched on it differs only in
   where TMP1 gets the bitmap pointer from: one LDR of
   CpuStateFrame::IosEcCodeBitMap. Non-iOS-ARM64EC builds do not see the switch.
2. CoreState.h compiled on the host for iOS ARM64EC: IosEcCodeBitMap is
   appended after the last existing field, within reach of a scaled LDR;
   other builds do not have it.
3. The frontend: ProcessInit reads the pointer through the TEB and PEB offsets
   the dispatcher walks (a static_assert pins them) after the TSD offset is
   imported and before InitCore emits the dispatcher; ThreadInit stores it in
   the frame before the frame is published to the CPU area. The switch:
   unset or anything but "0" enables when the pointer is known, "0" or a null
   pointer keeps the walk.
"""
from pathlib import Path
import importlib.util
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ev = load('fexpatch_eval', root / 'tests/host/fexpatch_eval.py')
import sys
sys.path.insert(0, str(root / 'tests/host'))
import fex_chain

fex = fex_chain.source(root, 'ec')
MARKER = "ec-bitmap-cache-v1 madeira-bcd"

CORE_STATE = 'FEXCore/include/FEXCore/Core/CoreState.h'
DISPATCH = 'FEXCore/Source/Interface/Core/Dispatcher/Dispatcher.cpp'
MODULE = 'Source/Windows/ARM64EC/Module.cpp'
patched = {rel: (fex / rel).read_text() for rel in (CORE_STATE, DISPATCH, MODULE)}
assert MARKER in patched[MODULE]

# 1. Partial evaluation of the dispatcher.
HEADER = 'void Dispatcher::EmitDispatcher() {'


def fold(text, on):
    """Evaluate `if (IosEcCodeBitMapCached) { A } else { B }` with a fixed value."""
    while True:
        m = re.search(r'\bif\s*\(\s*IosEcCodeBitMapCached\s*\)\s*\{', text)
        if not m:
            assert 'IosEcCodeBitMapCached' not in text, 'unfolded IosEcCodeBitMapCached form'
            return text
        close = ev.match_brace(text, m.end() - 1)
        rest = text[close + 1:]
        r = re.match(r'\s*else\s*\{', rest)
        assert r, 'IosEcCodeBitMapCached without an else block'
        else_close = ev.match_brace(rest, r.end() - 1)
        keep = text[m.end():close] if on else rest[r.end():else_close]
        text = text[:m.start()] + '{' + keep + '}' + rest[else_close + 1:]


def norm(text):
    return [t for t in ev.tokens(text) if t not in '{}']


def dispatcher(src, macros, on=None):
    body = ev.body(ev.preprocess(ev.strip_comments(src[DISPATCH]), macros), HEADER)
    return fold(body, on) if on is not None else body


IOS_EC = {'FEX_IOS_HOST': 1, 'ARCHITECTURE_arm64ec': 1, '_WIN32': 1}
OTHERS = {
    'iOS WOW64': {'FEX_IOS_HOST': 1, '_WIN32': 1},
    'ARM64EC': {'ARCHITECTURE_arm64ec': 1, '_WIN32': 1},
    'Linux arm64': {},
}
for name, macros in OTHERS.items():
    assert 'IosEcCodeBitMap' not in dispatcher(patched, macros), f'EmitDispatcher reads the cached pointer under {name}'

off = re.sub(r'\s+', ' ', dispatcher(patched, IOS_EC, False))
on = re.sub(r'\s+', ' ', dispatcher(patched, IOS_EC, True))
walk = ('{ mrs(TMP1, ARMEmitter::SystemRegister::TPIDRRO_EL0); and_(ARMEmitter::Size::i64Bit, TMP1, TMP1, ~7ULL); '
        'ldr(TMP1, TMP1, IosTebTsdOffset); ldr(TMP1, TMP1, TEB_PEB_OFFSET); ldr(TMP1, TMP1, PEB_EC_CODE_BITMAP_OFFSET); }')
cached = '{ ldr(TMP1, STATE_PTR(CpuStateFrame, IosEcCodeBitMap)); }'
assert off.count(walk) == 1 and on.count(cached) == 1, 'EC code check shape'
assert on.replace(cached, walk) == off, 'switched on, more than the bitmap pointer load changed'
check = on[on.index(cached):]
assert check.index('lsr(ARMEmitter::Size::i64Bit, TMP2, RipReg, 18);') < check.index('(void)tbz(TMP1, 0, &l_NotECCode);'), \
    'the bitmap test follows the load'
assert on.count('IosEcCodeBitMap') == 1, 'the cached pointer is read only by the loop top'

# 2. The frame layout, compiled on the host.
layout = r'''
#include <FEXCore/Core/CoreState.h>
#include <cstdio>
using Frame = FEXCore::Core::CpuStateFrame;
int main() {
  std::printf("%zu %zu %zu\n", offsetof(Frame, IosGuestBranchHistory), offsetof(Frame, IosEcCodeBitMap), sizeof(Frame));
}
'''
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / 'layout.cpp').write_text(layout)
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++20', '-w', '-DARCHITECTURE_arm64ec', '-DFEX_IOS_HOST=1',
                    '-I', str(fex / 'FEXCore/include'), '-I', str(fex / 'FEXHeaderUtils'),
                    '-I', str(fex / 'External/fmt/include'), str(tmp / 'layout.cpp'), '-o', str(tmp / 'run')], check=True)
    history, field, size = [int(x) for x in subprocess.run([str(tmp / 'run')], capture_output=True, text=True,
                                                            check=True).stdout.split()]
assert field == history + 272 and size >= field + 8, (history, field, size)  # appended after the old last field
assert field % 8 == 0 and field <= 32760
for macros in ({'FEX_IOS_HOST': 1}, {'ARCHITECTURE_arm64ec': 1}, {}):
    assert 'IosEcCodeBitMap' not in ev.preprocess(ev.strip_comments(patched[CORE_STATE]), macros)

# 3. The frontend.
module = patched[MODULE]
init = module.index('NTSTATUS ProcessInit() {')
block = module[module.index('    static_assert(offsetof(__TEB, Peb) == 0x60'):]
block = block[:block.index('    LogMan::Msg::IFmt("FEX: ec-bitmap-cache-v1 madeira-bcd')]
assert init < module.index('IosTebTsdOffset = *Published;', init) < module.index(block) < module.index('  CTX->InitCore();', init)
assert '0x60' in block and '0x368' in block
emitter_h = (fex / 'FEXCore/Source/Interface/Core/ArchHelpers/Arm64Emitter.h').read_text()
assert 'constexpr size_t TEB_PEB_OFFSET = 0x60;' in emitter_h and 'constexpr size_t PEB_EC_CODE_BITMAP_OFFSET = 0x368;' in emitter_h
thread = module[module.index('NTSTATUS ThreadInit() {'):]
store = '  Frame->IosEcCodeBitMap = IosEcCodeBitMapValue;\n'
assert thread.count(store) == 1 and thread.index('CTX->CreateThread(') < thread.index(store) < \
    thread.index('  CPUArea.StateFrame() = Thread->CurrentFrame;'), 'the frame gets the pointer before it is published'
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
assert 'extern "C" uint32_t IosEcCodeBitMapCached = 0;' in patched[DISPATCH]

workflow = (root / 'build/obj/build-definition.txt').read_text()
assert "b'ec-bitmap-cache-v1 madeira-bcd' not in module" in workflow
catalog = (root / 'build/tools/gen-config-catalog.py').read_text()
assert '"env.MADEIRA_FEX_EC_BITMAP_CACHE"' in catalog
assert 'key: "env.MADEIRA_FEX_EC_BITMAP_CACHE"' in (root / 'app/Madeira/ConfigCatalog.generated.swift').read_text()

print(f'EC bitmap cache: EmitDispatcher switched off walks TEB -> PEB, switched on only the bitmap pointer load differs, '
      f'other builds unchanged; IosEcCodeBitMap appended at {field}; ProcessInit reads it before InitCore, ThreadInit stores '
      'it before publishing the frame; MADEIRA_FEX_EC_BITMAP_CACHE=0 or a null pointer keeps the walk')
