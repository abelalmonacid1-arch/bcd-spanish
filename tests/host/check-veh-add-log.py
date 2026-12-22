#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[veh] add: which of a 32-bit program's own modules registers an exception handler (round 624; log only).

osu! (SV6C4C), Deadpool and Diablo II end after an exception one of the program's handlers took, and no log said whose handler. Wine (the
wine submodule) logs the registration in ntdll (RtlAddVectoredExceptionHandler, RtlAddVectoredContinueHandler) and kernelbase
(SetUnhandledExceptionFilter) with module+RVA, leaves Windows' and Wine's own files out (a path under \\windows\\), and stops at 16 lines a process.

Checks: the helper (cut from wine/dlls/ntdll/exception.c; kernelbase/debug.c carries the same one) compiled on the host against a fake
loader: a game module, a system module (left out, also in upper case), a handler in no module, the 16-line cap; each registration call
logs first and then registers as before; both files compile for i686 and x86_64 with the repo's llvm-mingw (when present); CI runs this check.
"""
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + detail) if (detail and not cond) else ''))
    ok = ok and bool(cond)


wine = root / 'wine'
exc, dbg = wine / 'dlls/ntdll/exception.c', wine / 'dlls/kernelbase/debug.c'
if not (exc.is_file() and dbg.is_file()):
    print('SKIP: no wine sources (check out the submodule)')
    sys.exit(0)
exc_text, dbg_text = exc.read_text(), dbg.read_text()


def helper(text):
    a = text.index('/* madeira-bcd: [veh] add (')
    b = text.index('static void bcd_veh_log_owner(', a)
    return text[a:text.index('\n}\n', b) + 3]


HELPER = helper(exc_text)
check('kernelbase carries the same helper as ntdll', helper(dbg_text) == HELPER)
check('the registration logs first, then registers as before',
      re.search(r'RtlAddVectoredContinueHandler\( ULONG first, PVECTORED_EXCEPTION_HANDLER func \)\n\{\n'
                r'    bcd_veh_log_owner\( "continue", first, func \);   /\* madeira-bcd: \[veh\] add \*/\n'
                r'    return add_vectored_handler\( &vectored_continue_handlers, first, func \);\n\}', exc_text) is not None
      and re.search(r'RtlAddVectoredExceptionHandler\( ULONG first, PVECTORED_EXCEPTION_HANDLER func \)\n\{\n'
                    r'    bcd_veh_log_owner\( "exception", first, func \);   /\* madeira-bcd: \[veh\] add \*/\n'
                    r'    return add_vectored_handler\( &vectored_exception_handlers, first, func \);\n\}', exc_text) is not None
      and re.search(r'SetUnhandledExceptionFilter\(\n    LPTOP_LEVEL_EXCEPTION_FILTER filter \)\n\{\n'
                    r'    bcd_veh_log_owner\( "unhandled-filter", 0, filter \);   /\* madeira-bcd: \[veh\] add \*/\n'
                    r'    return InterlockedExchangePointer\( \(void \*\*\)&top_filter, filter \);\n\}', dbg_text) is not None)
check('the helper only reads and prints (no write, no lock, no allocation)',
      not [t for t in ('RtlAllocateHeap', 'RtlEnterCriticalSection', 'WriteFile', 'NtWrite', 'memcpy') if t in HELPER])

harness = r'''
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
typedef int BOOL; typedef unsigned short WCHAR; typedef unsigned int ULONG; typedef long LONG; typedef unsigned long ULONG_PTR;
#define TRUE 1
#define FALSE 0
#define L
typedef struct { unsigned short Length, MaximumLength; WCHAR *Buffer; } UNICODE_STRING;
typedef struct { void *DllBase; UNICODE_STRING FullDllName, BaseDllName; } LDR_DATA_TABLE_ENTRY;
#define InterlockedIncrement(p) (__sync_add_and_fetch((p), 1))
#define ERR(...) printf(__VA_ARGS__)
static char game[0x2000], sys32[0x1000], jit[16];
static WCHAR gfull[64], gbase[16], sfull[64], sbase[16];
static LDR_DATA_TABLE_ENTRY gmod, smod;
static void wset(WCHAR *d, const char *s, UNICODE_STRING *u) { size_t i; for (i = 0; s[i]; i++) d[i] = (unsigned char)s[i]; d[i] = 0;
                                                                if (u) { u->Buffer = d; u->Length = (unsigned short)(i * 2); } }
static const char *debugstr_w(const WCHAR *w) { static char out[64]; size_t i; for (i = 0; w && w[i] && i < 63; i++) out[i] = (char)w[i]; out[i] = 0; return out; }
static int LdrFindEntryForAddress(const void *a, LDR_DATA_TABLE_ENTRY **m)
{
    if ((const char *)a >= game && (const char *)a < game + sizeof(game)) { *m = &gmod; return 0; }
    if ((const char *)a >= sys32 && (const char *)a < sys32 + sizeof(sys32)) { *m = &smod; return 0; }
    return 1;
}
''' + HELPER.replace('L"\\\\windows\\\\"', 'u"\\\\windows\\\\"') + r'''
int main(int argc, char **argv)
{
    int i;
    gmod.DllBase = game; wset(gfull, "C:\\Games\\osu!\\osu!auth.dll", &gmod.FullDllName); wset(gbase, "osu!auth.dll", &gmod.BaseDllName);
    smod.DllBase = sys32; wset(sfull, argc > 1 ? "C:\\WINDOWS\\SysWOW64\\kernelbase.dll" : "C:\\windows\\system32\\ntdll.dll", &smod.FullDllName);
    wset(sbase, "ntdll.dll", &smod.BaseDllName);
    bcd_veh_log_owner("exception", 1, game + 0x1234);
    bcd_veh_log_owner("exception", 0, sys32 + 0x10);
    bcd_veh_log_owner("continue", 0, jit);
    bcd_veh_log_owner("unhandled-filter", 0, 0);
    for (i = 0; i < 20; i++) bcd_veh_log_owner("exception", 0, game + i);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    c = Path(tmp) / 't.c'
    c.write_text(harness)
    exe = Path(tmp) / 't'
    cc = subprocess.run([os.environ.get('CC', 'cc'), '-O1', '-Wall', '-Wno-unused-function', '-o', str(exe), str(c)], capture_output=True, text=True)
    check('the helper compiles on the host (-Wall)', cc.returncode == 0 and 'warning' not in cc.stderr, cc.stderr[-2000:])
    if cc.returncode == 0:
        out = subprocess.run([str(exe)], capture_output=True, text=True).stdout
        lines = out.splitlines()
        check('a game module\'s handler: kind, first, address, module+RVA',
              lines[:1] and lines[0].startswith('[veh] add exception first=1 handler=') and lines[0].endswith(' = osu!auth.dll+0x1234'), out[:300])
        check('a handler in Windows\' or Wine\'s own files is left out; one in no module says so; a NULL filter is not logged',
              'ntdll.dll' not in out and '[veh] add continue first=0 handler=' in out and 'in no module (generated code)' in out
              and 'unhandled-filter' not in out, out[:400])
        check('16 lines a process at most', len(lines) == 16, str(len(lines)))
        up = subprocess.run([str(exe), 'upper'], capture_output=True, text=True).stdout
        check('the system path test ignores case (C:\\WINDOWS\\SysWOW64)', 'kernelbase' not in up and 'ntdll' not in up)

tc = root / 'toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin'
if (tc / 'i686-w64-mingw32-clang').exists():
    for tgt in ('i686', 'x86_64'):
        for rel in ('dlls/ntdll/exception.c', 'dlls/kernelbase/debug.c'):
            r = subprocess.run([str(tc / (tgt + '-w64-mingw32-clang')), '-fsyntax-only', '-O2', '-Wall', '-Wno-unused-function', '-D__WINESRC__', '-D_NTSYSTEM_',
                                '-D_KERNELBASE_', '-DWINBASEAPI=', '-D_WIN32_WINNT=0x0A00', '-I' + str(wine / Path(rel).parent),
                                '-I' + str(wine / 'build-macos/include'), '-I' + str(wine / 'include'), str(wine / rel)],
                               capture_output=True, text=True)
            check(f'{rel} compiles for {tgt}', r.returncode == 0 and ' warning' not in r.stderr, r.stderr[-1500:])
else:
    print('note: no llvm-mingw in this tree; the compile runs in the full tree')

wf = (root / 'build/obj/build-definition.txt').read_text()
check('CI runs this check', 'python3 tests/host/check-veh-add-log.py' in wf)
print('PASS' if ok else 'FAIL')
raise SystemExit(0 if ok else 1)
