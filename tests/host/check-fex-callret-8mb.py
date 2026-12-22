#!/usr/bin/env python3
"""Check the 8 MiB ARM64EC call-return stack in the FEX source the ARM64EC module is built from (build/src/fex-xtajit64).

The reservation is 8 MiB; the JIT window it relies on is still the [2 MiB, 6 MiB)
one (BranchOps.cpp's CALL push / RET pop sites and the dispatcher's reset target),
the dispatcher's whole-region test shifts by 23, and no SIZE/4 default is left.
"""
from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / 'tests/host'))
import fex_chain

fex = fex_chain.source(root, 'ec')
MARKER = 'madeira-bcd: 8 MiB call-return stack'

WINDOW_CHECKS = (
    ('FEXCore/Source/Interface/Core/JIT/BranchOps.cpp', 'add(ARMEmitter::Size::i64Bit, TMP1, TMP1, 0x200000);', 3),
    ('FEXCore/Source/Interface/Core/JIT/BranchOps.cpp', 'lsr(ARMEmitter::Size::i64Bit, TMP1, TMP1, 22);', 3),
    ('FEXCore/Source/Interface/Core/JIT/BranchOps.cpp', 'add(ARMEmitter::Size::i64Bit, REG_CALLRET_SP, REG_CALLRET_SP, 0x400000);', 3),
    ('FEXCore/Source/Interface/Core/Dispatcher/Dispatcher.cpp', 'add(ARMEmitter::Size::i64Bit, REG_CALLRET_SP, REG_CALLRET_SP, 0x400000);', 1),
)
for rel, needle, minimum in WINDOW_CHECKS:
    assert (fex / rel).read_text().count(needle) >= minimum, f'{rel}: the JIT window changed ({needle!r})'

h = (fex / 'FEXCore/include/FEXCore/Debug/InternalThreadState.h').read_text()
size = int(re.search(r'CALLRET_STACK_SIZE \{(0x[0-9a-f]+)\}', h).group(1), 16)
default = int(re.search(r'CALLRET_DEFAULT_OFFSET \{(0x[0-9a-f]+)\}', h).group(1), 16)
live = int(re.search(r'CALLRET_LIVE_OFFSET \{(0x[0-9a-f]+)\}', h).group(1), 16)
live_size = int(re.search(r'CALLRET_LIVE_SIZE \{(0x[0-9a-f]+)\}', h).group(1), 16)
assert size == 8 << 20 and default == 4 << 20 and live == 2 << 20 and live_size == 4 << 20
assert live + live_size <= size and live <= default < live + live_size
d = (fex / 'FEXCore/Source/Interface/Core/Dispatcher/Dispatcher.cpp').read_text()
assert 'lsr(ARMEmitter::Size::i64Bit, TMP1, TMP1, 23);' in d and MARKER in d
assert 'lsr(ARMEmitter::Size::i64Bit, TMP1, TMP1, 24);' not in d
assert 1 << 23 == size
for rel in ('FEXCore/Source/Interface/Core/Core.cpp', 'Source/Windows/Common/CallRetStack.h'):
    assert 'CALLRET_STACK_SIZE / 4' not in (fex / rel).read_text(), rel
print('PASS')
