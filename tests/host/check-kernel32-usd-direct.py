#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The 64-bit kernel32's tick count without a fault per call (build 663).

The change is in dlls/kernel32/sync.c of the wine-pe-kernel32-usd-direct worktree (build/src/wine-pe-kernel32-usd-direct, or
the Wine directory in $WINE_SRC), built as kernel32-usd.dll.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + str(detail)[:1500]) if (detail and not cond) else ''))
    ok = ok and bool(cond)


MARKER = 'madeira-bcd kernel32 usd-direct'
ARM = '#if defined(__aarch64__) || defined(__arm64ec__)\n'

# (a) the worktree's sync.c
sync = next((c / 'dlls/kernel32/sync.c' for c in (Path(os.environ.get('WINE_SRC', '/nonexistent')), root / 'build/src/wine-pe-kernel32-usd-direct')
             if (c / 'dlls/kernel32/sync.c').is_file()), None)
if not sync:
    print('SKIP: no wine-pe-kernel32-usd-direct source (run tools/src.sh wine-pe-kernel32-usd-direct or set WINE_SRC)')
    sys.exit(0 if ok else 1)
text = sync.read_text()
m = text.find(MARKER)
start = text.rfind(ARM, 0, m) if m >= 0 else -1
block = text[start:text.index('#endif\n', m) + len('#endif\n')] if start >= 0 else ''

# (b) the ARM64 branch on the host
branch = block.split(ARM, 1)[1].split('#else\n', 1)[0] if block else ''
harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
typedef unsigned long ULONG; typedef unsigned long long ULONGLONG; typedef uintptr_t ULONG_PTR; typedef long NTSTATUS;
typedef unsigned int DWORD; typedef void *HANDLE; typedef int PROCESSINFOCLASS;
#define WINAPI
#define DECLSPEC_HOTPATCH
struct _KUSER_SHARED_DATA { char pad[0x320]; struct { ULONG LowPart; ULONG High1Time; ULONG High2Time; } TickCount; };
static HANDLE GetCurrentProcess(void) { return (HANDLE)~(ULONG_PTR)0; }
static int mode, asked;
static struct _KUSER_SHARED_DATA page;
static NTSTATUS NtQueryInformationProcess( HANDLE h, PROCESSINFOCLASS c, void *info, ULONG size, ULONG *ret )
{
    asked++;
    if (h != GetCurrentProcess() || c != 1011 || size != sizeof(ULONG_PTR)) return 0xc0000003;
    if (mode == 1) return 0xc0000003;                      /* not BCD: an unknown class */
    *(ULONG_PTR *)info = mode == 2 ? 0 : (ULONG_PTR)&page; /* 2: not mapped yet */
    return 0;
}
''' + branch + r'''
static ULONGLONG GetTickCount64(void)
{
    ULONG high, low;
    do
    {
        high = user_shared_data->TickCount.High1Time;
        low = user_shared_data->TickCount.LowPart;
    }
    while (high != user_shared_data->TickCount.High2Time);
    return (ULONGLONG)high << 32 | low;
}
static DWORD GetTickCount(void) { return user_shared_data->TickCount.LowPart; }
int main( int argc, char **argv )
{
    mode = atoi( argv[1] );
    page.TickCount.LowPart = 0x89abcdef; page.TickCount.High1Time = page.TickCount.High2Time = 0x12;
    if (mode == 0)
    {
        if (GetTickCount() != 0x89abcdef || GetTickCount64() != 0x1289abcdefULL || GetTickCount() != 0x89abcdef) return 2;
        if (asked != 1) return 3;                           /* asked once, then the cached answer */
        printf( "direct\n" );
        return 0;
    }
    if (mode == 1)
    {
        if ((ULONG_PTR)bcd_user_shared_data() != 0x7ffe0000 || (ULONG_PTR)bcd_user_shared_data() != 0x7ffe0000 || asked != 1) return 4;
        printf( "old address for good\n" );
        return 0;
    }
    if ((ULONG_PTR)bcd_user_shared_data() != 0x7ffe0000) return 5;
    mode = 0;
    if (bcd_user_shared_data() != &page || asked != 2 || GetTickCount() != 0x89abcdef || asked != 2) return 6;
    printf( "asked again until known\n" );
    return 0;
}
'''
cc = os.environ.get('CC', 'cc')
if shutil.which(cc):
    with tempfile.TemporaryDirectory(prefix='bcd-k32usd-c-') as t:
        c = Path(t) / 'k.c'
        exe = Path(t) / 'k'
        c.write_text(harness)
        b = subprocess.run([cc, '-std=gnu11', '-Wall', '-Werror', '-Wno-unused-function', '-fsanitize=address,undefined', str(c), '-o', str(exe)],
                           capture_output=True, text=True)
        check('the ARM64 branch compiles on the host (-Wall -Werror, sanitizers)', b.returncode == 0, b.stderr[-1500:])
        if b.returncode == 0:
            for m, said in (('0', 'direct'), ('1', 'old address for good'), ('2', 'asked again until known')):
                r = subprocess.run([str(exe), m], capture_output=True, text=True)
                check(f'case {m}: {said}', r.returncode == 0 and said in r.stdout, f'exit {r.returncode} {r.stdout} {r.stderr[-500:]}')
else:
    print('skip: no C compiler for (b)')

# (c) the verifier
tools = os.environ.get('MINGW') or str(root / 'toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin')
shipped = root / 'app/Madeira/arm64ec-windows/kernel32.dll'
if shipped.is_file() and (shutil.which('llvm-objdump') or Path(tools, 'llvm-objdump').exists()):
    env = dict(os.environ, PATH=tools + os.pathsep + os.environ.get('PATH', ''))
    r = subprocess.run([sys.executable, str(root / 'tools/verify-kernel32-usd.py'), str(shipped), str(shipped)], capture_output=True, text=True, env=env)
    check('verify-kernel32-usd.py refuses the shipped kernel32.dll as the changed one', r.returncode != 0 and 'still builds 0x7ffe0000' in (r.stdout + r.stderr),
          r.stdout + r.stderr)
    usd = root / 'app/Madeira/arm64ec-windows/kernel32-usd.dll'
    if usd.is_file():
        r = subprocess.run([sys.executable, str(root / 'tools/verify-kernel32-usd.py'), str(usd), str(shipped)], capture_output=True, text=True, env=env)
        check('the built kernel32-usd.dll passes the verifier', r.returncode == 0, r.stdout + r.stderr)
else:
    print('skip: no llvm-objdump or shipped kernel32.dll for the verifier')

print('PASS' if ok else 'FAILED: kernel32 usd-direct')
sys.exit(0 if ok else 1)
