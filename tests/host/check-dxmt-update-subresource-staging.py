#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""DXMT UpdateSubresource(1) on a STAGING buffer is dropped instead of crashing the encode thread (night round 2026-11-11, G4 S12).

FIFA 23 (HPM5D7, KAXT96, build 626) died 22 s in on DXMT's encode thread at d3d11.dll+0x98818, the buffer lambda of UpdateSubresource1
reading an empty captured buffer (`ldr x19,[x8,#8]`, x8 = 0): StagingBuffer::buffer() is an empty Rc. DXMT's UpdateSubresource1 takes the
buffer before the staging allocation and the blit encoder switch and returns when it is empty, with a capped
[update-subresource-staging] log line. This check reads d3d11_context_impl.cpp in the dxmt submodule and in build/src/dxmt-d3d11-src, the
source of d3d11-src.dll (FIFA 23 is 64-bit and gets the fix through it, selected by env.MADEIRA_D3D11_SRC = 1), and the auto-tune rule.
"""
import pathlib, sys

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name)
    if not cond:
        ok = False
        if detail:
            print('     ' + str(detail)[:1500])


wf = (R / 'build/obj/build-definition.txt').read_text()
check('CI runs this check', 'python3 tests/host/check-dxmt-update-subresource-staging.py' in wf)

for label, src in (('dxmt', R / 'dxmt/src'), ('d3d11-src', R / 'build/src/dxmt-d3d11-src/src')):
    s = (src / 'd3d11/d3d11_context_impl.cpp').read_text()
    fn = s[s.index('UpdateSubresource1(\n      ID3D11Resource *pDstResource'):]
    fn = fn[:fn.index('DiscardResource(')]
    guard = fn.index('if (!dst_rc)')
    check(f'{label}: the empty-buffer test comes before the staging allocation, the blit encoder switch and the command',
          fn.index('auto dst_rc = bindable->buffer();') < guard < fn.index('AllocateStagingBuffer(copy_len, 16)')
          < fn.index('SwitchToBlitEncoder(CommandBufferState::UpdateBlitEncoderActive)') < fn.index('EmitOP('), fn)
    check(f'{label}: the emitted command captures the buffer it tested', 'dst = std::move(dst_rc), copy_offset, copy_len' in fn)
    check(f'{label}: the encoder body is a buffer to buffer copy of the staged bytes',
          'cmd.type = WMTBlitCommandCopyFromBufferToBuffer;' in fn and 'cmd.src = staging_buffer;' in fn
          and 'cmd.dst = dst_buffer->buffer();' in fn and 'cmd.dst_offset = copy_offset + dst_offset;' in fn)
    check(f'{label}: the log line is capped (8, then powers of two) and says what the buffer is',
          '(n <= 8 || !(n & (n - 1)))' in fn and '[update-subresource-staging] skipped #' in fn and 'return;' in fn[guard:guard + 400])
    check(f'{label}: the dynamic-buffer paths above it return before the guard',
          fn.index('GetDynamicBuffer(pDstResource') < guard and fn.count('Map(pDstResource') == 2)
    check(f'{label}: <atomic> is included for the counter', '#include <atomic>' in s)

rules = (R / 'build/tools/autotune_rules.py').read_text()
blk = rules[rules.index('"id": "dxmt-update-subresource-staging-null"'):] if '"id": "dxmt-update-subresource-staging-null"' in rules else ''
blk = blk[:blk.index('\n    },\n')] if blk else ''
check('auto-tune answers the crash with d3d11-src.dll (no "fixed in" claim: the 64-bit default DLL is unchanged)',
      '"lines": ["env.MADEIRA_D3D11_SRC = 1"]' in blk and '"fixedIn"' not in blk.split('"evidence"')[0] and 'd3d11.dll+0x98818' in blk, blk[:300])
check('its fixture is there and proposes that line',
      (R / 'tests/fixtures/autotune/fifa-23-update-subresource-staging-2026-11-03.expect').is_file()
      and 'dxmt-update-subresource-staging-null' in (R / 'tests/fixtures/autotune/fifa-23-update-subresource-staging-2026-11-03.expect').read_text())
print('PASS: DXMT UpdateSubresource on a staging buffer' if ok else 'FAILED: DXMT UpdateSubresource on a staging buffer')
sys.exit(0 if ok else 1)
