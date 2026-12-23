#!/usr/bin/env python3
# Portions copyright 2026 125hz: code taken from https://github.com/willfaust/Madeira (pull request #559)
# under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""[sc-rph]: the browser CefApp hands out the renderer app's handler; no Wine runs.

Under --single-process Chromium asks the browser CefApp for the renderer's
CefRenderProcessHandler, and Social Club's browser app returns NULL, so the page
bridge never ran (launcher log 2026-10-04 12:56: the launcher's pages loaded,
nobody opened the per-page IPC channels, SC_INIT_ERR_WEBSITE_FAILED_LOAD after
75 s). build/ntdll-unix/virtual_ios.c installs a small thunk in the helper's own
image at map time and points the browser app's GetRenderProcessHandler slot at it.

This checks the patch structurally for every analysed helper build
(ios_sch_builds), without a Wine run and without reproducing the helper's own
code (the owner's SocialClubHelper.exe is never committed):
  - each build's thunk is tests/host/sc-render-handler.S assembled against that
    build's RVAs, and a self-consistent position-independent x64 blob: its
    rip-relative rel32 displacements land exactly on the cache slot and the
    three helper routines it names (operator new, the renderer-app constructor
    and the handler getter), each the start of a guarded digest window; its
    short branches stay inside the blob; it ends in ret;
  - every hook overwrites only bytes inside a guarded digest window.
Needs python3 and binutils (as, ld, objcopy).
madeira-bcd: without GNU as (the macOS runner's `as` is Apple's) the thunk is not reassembled and a note says so;
every other check runs. MADEIRA_SC_ASM=1 forces the reassembly (GNU-compatible tools first on PATH).
"""
from pathlib import Path
import re
import struct
import subprocess
import tempfile


def gnu_as():
    """madeira-bcd: GNU as answers --version with 'GNU assembler'."""
    try:
        out = subprocess.run(['as', '--version'], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except OSError:
        return False
    return 'GNU assembler' in out.stdout + out.stderr


import os
REASSEMBLE = os.environ.get('MADEIRA_SC_ASM') == '1' or gnu_as()
if not REASSEMBLE:
    print('note: no GNU as on PATH: the thunks are not reassembled from tests/host/sc-render-handler.S '
          '(MADEIRA_SC_ASM=1 forces it); the other checks run', flush=True)

root = Path(__file__).resolve().parents[2]
native = (root / 'build/ntdll-unix/virtual_ios.c').read_text()


def define(name):
    m = re.search(r'#define %s\s+(0x[0-9a-fA-F]+u?|[0-9]+)' % name, native)
    t = m.group(1).rstrip('uU')
    return int(t, 16) if t.startswith('0x') else int(t)


def array_bytes(name):
    start = native.index('static const unsigned char ' + name + '[')
    body = native[start:native.index('};', start) + 2]
    return bytes(int(x, 16) for x in re.findall(r'0x([\da-fA-F]{2})', body[body.index('{'):]))


def table(name):
    start = native.index(' ' + name + '[] =')
    return native[start:native.index('\n};', start)]


def value(token):
    return define(token) if token.startswith('IOS') else int(token, 16)


# Each build's thunk callees beyond ios_sch_builds: operator new and the
# renderer app's constructor (both guarded as digest windows).
BUILDS = [
    dict(name='first build', prefix='IOS_SCH_', suffix='', text_vs=0x17f34c, text_raw=0x17f400,
         data_vs=0x43bc, new=0x13e708, ctor=0x69a0),
    dict(name='2.4.0.296', prefix='IOS_SCH296_', suffix='296', text_vs=define('IOS_SCH296_TEXT_VS'),
         text_raw=define('IOS_SCH296_TEXT_RAW'), data_vs=define('IOS_SCH296_DATA_VS'), new=0x1622b8, ctor=0x73c0),
    dict(name='2.4.0.302', prefix='IOS_SCH302_', suffix='302', text_vs=define('IOS_SCH302_TEXT_VS'),
         text_raw=define('IOS_SCH302_TEXT_RAW'), data_vs=define('IOS_SCH302_DATA_VS'), new=0x162928, ctor=0x73c0),
    dict(name='2.4.0.319', prefix='IOS_SCH319_', suffix='319', text_vs=define('IOS_SCH319_TEXT_VS'),
         text_raw=define('IOS_SCH319_TEXT_RAW'), data_vs=define('IOS_SCH319_DATA_VS'), new=0x163eb8, ctor=0x73c0),
]
builds = re.search(r'ios_sch_builds\[\] =\n\{(.*?)\n\};', native, re.S)[1]
assert re.findall(r'\n    \{ (IOS_SCH\w*?)STAMP,', builds) == [b['prefix'] for b in BUILDS], \
    'every analysed build is checked, in table order'

with tempfile.TemporaryDirectory(prefix='madeira-sc-rph-') as name:
    folder = Path(name)
    for build in BUILDS:
        P, s = build['prefix'], build['suffix']
        d = lambda macro: define(P + macro)
        THUNK, CACHE, GET = d('THUNK'), d('CACHE'), d('GET_HANDLER')
        NEW, CTOR = build['new'], build['ctor']
        DATA = define('IOS_SCH_DATA') if not s else d('DATA')

        # --- the thunk blob: assembled from source, then decoded ---------------
        thunk = array_bytes('ios_sch%s_thunk' % s)
        assert len(thunk) == 112, len(thunk)
        (folder / 'link.ld').write_text(
            'SECTIONS { .text 0x%x : { *(.text) } }\n' % THUNK +
            'helper_new = %d;\nrenderer_app_ctor = %d;\nget_handler = %d;\ncache = %d;\n' % (NEW, CTOR, GET, CACHE))
        if REASSEMBLE:
            subprocess.run(['as', '--64', str(root / 'tests/host/sc-render-handler.S'), '-o', str(folder / 'a.o')],
                           check=True)
            subprocess.run(['ld', '-T', str(folder / 'link.ld'), str(folder / 'a.o'), '-o', str(folder / 'a.elf')],
                           check=True)
            subprocess.run(['objcopy', '-O', 'binary', '--only-section=.text', str(folder / 'a.elf'),
                            str(folder / 'a.bin')], check=True)
            assert (folder / 'a.bin').read_bytes() == thunk, build['name']
        assert 0xc3 in thunk, 'the thunk returns'

        # Every `e8 <rel32>` (call) and `48 8b 05 / 48 89 05 <rel32>` (cache
        # load/store): resolve the target from the instruction address.
        targets = {}
        i = 0
        while i < len(thunk) - 4:
            if thunk[i] == 0xe8:                              # call rel32
                disp = struct.unpack_from('<i', thunk, i + 1)[0]
                targets.setdefault('call', []).append((THUNK + i + 5 + disp))
                i += 5
                continue
            if thunk[i:i + 3] in (b'\x48\x8b\x05', b'\x48\x89\x05'):   # mov rax,[rip+x] / mov [rip+x],rax
                disp = struct.unpack_from('<i', thunk, i + 3)[0]
                targets.setdefault('cache', []).append((THUNK + i + 7 + disp))
                i += 7
                continue
            i += 1
        assert sorted(set(targets['call'])) == sorted({NEW, CTOR, GET}), [hex(x) for x in targets['call']]
        assert set(targets['cache']) == {CACHE}, [hex(x) for x in targets['cache']]
        # short branches (0x74/0x75/0xeb rel8) stay inside the blob
        i = 0
        while i < len(thunk) - 1:
            if thunk[i] in (0x74, 0x75, 0xeb):
                dest = i + 2 + struct.unpack_from('<b', thunk, i + 1)[0]
                assert 0 <= dest < len(thunk), (hex(THUNK + i), dest)
            i += 1

        # --- guarded windows, destinations and hooks ---------------------------
        code = [(value(m[1]), int(m[2], 16)) for m in
                re.finditer(r'\{ (IOS_SCH\w+|0x[\da-f]+), (0x[\da-f]+),', table('ios_sch%s_code' % s))]
        for target in (NEW, CTOR, GET, d('GET_NULL'), d('WEBKIT')):
            assert any(rva == target for rva, _ in code), (build['name'], hex(target), 'guarded window start')
        blobs = [(value(m[1]), m[2], int(m[3], 16), int(m[4])) for m in re.finditer(
            r'\{ (IOS_SCH\w+), (ios_sch\w+), sizeof\(\2\),\s*(0|0xcc), ([01]),', table('ios_sch%s_blob' % s))]
        assert (THUNK, 'ios_sch%s_thunk' % s, 0, 0) in blobs, 'the thunk lands only on zero bytes'
        zeros = [(value(m[1]), int(m[2])) for m in
                 re.finditer(r'\{ (IOS_SCH\w+), (\d+),', table('ios_sch%s_zero' % s))]
        assert (CACHE, 8) in zeros, 'the cache slot starts out zero'
        text_end = (0x1000 + build['text_vs'] + 0xfff) & ~0xfff
        # Past VirtualSize, inside .text's last page. 2.4.0.296's and 2.4.0.302's raw data run
        # past its VirtualSize, so its tail is zeros from the file; the first
        # build's lies past its raw data. Either way ios_sch_mismatch checks it.
        assert 0x1000 + build['text_vs'] <= THUNK and THUNK + len(thunk) <= text_end, \
            'thunk past .text VirtualSize, inside its last page'
        assert DATA + build['data_vs'] <= CACHE and CACHE + 8 <= (DATA + build['data_vs'] + 0xfff) & ~0xfff, \
            'cache in .data page slack'
        hooks = [(value(m[1]), int(m[2])) for m in
                 re.finditer(r'\{ (IOS_SCH\w+|0x[\da-f]+), IOS_SCH\w+, (\d), 0xe[89], [01] \}',
                             table('ios_sch%s_hook' % s))]
        assert hooks, build['name']
        for site, span in hooks:
            assert 5 <= span and any(rva <= site and site + span <= rva + n for rva, n in code), \
                (build['name'], hex(site), 'hook overwrites only guarded bytes')
        print('PASS: %s: the thunk is sc-render-handler.S at 0x%x; its rel32s hit the cache, new, ctor and getter; '
              '%d hooks stay inside guarded windows' % (build['name'], THUNK, len(hooks)))
