#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Blocks of an executable heap are flushed from the translator (build 632; i386 only), in the wine submodule's dlls/ntdll/heap.c.

Terraria crashed right after making a character: a heap created with HEAP_CREATE_ENABLE_EXECUTE hands freed bytes out again and the
program (Wine Mono's dynamic methods) writes new code into them without a flush, which x86 does not need; FEX had turned off its write trap
for Mono's process and ran what it had translated from the old code. heap.c (upstream Madeira's wine commit e7685ffad) calls
NtFlushInstructionCache for each block RtlAllocateHeap hands out of an executable heap and for a block RtlReAllocateHeap grows in place.
MADEIRA_HEAP_EXEC_FLUSH=0 turns it off.

Checks: (a) heap.c carries the switch, its environment read and the flush in RtlAllocateHeap and RtlReAllocateHeap; (b) every line of it
is inside an "#ifdef __i386__" region (a preprocessor walk of the file), so no other architecture compiles any of it; (c) the helper and
the switch's read, cut from heap.c and compiled on the host with fake Nt calls: an executable heap flushes the block it hands out
(address and size), a plain heap, a NULL block and a failed allocation flush nothing, MADEIRA_HEAP_EXEC_FLUSH=0 turns it off and any
other value leaves it on; (d) with the repo's llvm-mingw (when present) heap.c compiles for i686 and x86_64; (e) the build runs this check.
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


heap_c = root / 'wine/dlls/ntdll/heap.c'
if not heap_c.is_file():
    print('SKIP: no wine sources (check out the submodule)')
else:
    src = heap_c.read_text()
    # (a) the switch, its read and the flush calls
    check('heap.c carries the executable heap flush switch and its environment read',
          'static BOOL madeira_heap_exec_flush = TRUE;' in src and 'L"MADEIRA_HEAP_EXEC_FLUSH"' in src)
    calls = [l for l in src.split('\n') if 'madeira_heap_flush_exec(' in l and 'static inline' not in l]
    check('the flush is called from the allocation paths', len(calls) >= 2, str(calls))

    with tempfile.TemporaryDirectory() as t:
        # (b) every added line sits inside "#ifdef __i386__"
        def i386_lines(text):
            """line numbers (1-based) that are inside a '#ifdef __i386__' group that is not in its '#else'"""
            stack, out = [], set()
            for n, line in enumerate(text.split('\n'), 1):
                m = re.match(r'\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b(.*)', line)
                if m:
                    kind, rest = m.group(1), m.group(2).strip()
                    if kind in ('if', 'ifdef', 'ifndef'):
                        stack.append([kind, rest, False])
                    elif kind in ('else', 'elif') and stack:
                        stack[-1][2] = True
                    elif kind == 'endif' and stack:
                        stack.pop()
                    continue
                if any(k == 'ifdef' and r == '__i386__' and not e for k, r, e in stack):
                    out.add(n)
            return out
        inside = i386_lines(src)
        mine = [n for n, l in enumerate(src.split('\n'), 1)
                if 'madeira_heap_flush_exec' in l or 'madeira_heap_exec_flush' in l or 'MADEIRA_HEAP_EXEC_FLUSH' in l]
        outside = [n for n in mine if n not in inside]
        check('all %d lines of it are inside "#ifdef __i386__"' % len(mine), mine and not outside,
              'outside: ' + str([(n, src.split('\n')[n - 1]) for n in outside[:5]]))

        # (c) the helper and the switch on the host
        i = src.index('static BOOL madeira_heap_exec_flush = TRUE;')
        j = src.index('\n}\n', src.index('static inline void madeira_heap_flush_exec')) + 3
        helper = src[i:j]
        k = src.index('    RtlInitUnicodeString( &name, L"MADEIRA_HEAP_EXEC_FLUSH" );')
        read = src[k:src.index('    if (madeira_heap_policy)', k)].replace('L"', 'u"')
        harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>
typedef int BOOL; typedef unsigned short WCHAR; typedef unsigned long SIZE_T; typedef int NTSTATUS; typedef void *HANDLE;
typedef struct { unsigned short Length, MaximumLength; WCHAR *Buffer; } UNICODE_STRING;
#define TRUE 1
#define FALSE 0
#define L u
#define HEAP_CREATE_ENABLE_EXECUTE 0x00040000
#define HEAP_GROWABLE 0x00000002
#define NtCurrentProcess() ((HANDLE)-1)
struct heap { unsigned int flags; };
static int flushes; static void *last_ptr; static SIZE_T last_size; static HANDLE last_proc;
static NTSTATUS NtFlushInstructionCache(HANDLE p, const void *a, SIZE_T s) { flushes++; last_proc = p; last_ptr = (void *)a; last_size = s; return 0; }
static const char *fake_env;      /* the value of MADEIRA_HEAP_EXEC_FLUSH, or NULL when unset */
static void RtlInitUnicodeString(UNICODE_STRING *u, const WCHAR *s) { u->Buffer = (WCHAR *)s; u->Length = 0; while (s[u->Length]) u->Length++; u->Length *= 2; u->MaximumLength = u->Length + 2; }
static NTSTATUS RtlQueryEnvironmentVariable_U(void *env, UNICODE_STRING *name, UNICODE_STRING *value)
{
    if (!fake_env || name->Length != 2 * strlen("MADEIRA_HEAP_EXEC_FLUSH") || name->Buffer[0] != 'M') return -1;
    for (value->Length = 0; fake_env[value->Length / 2]; value->Length += 2) value->Buffer[value->Length / 2] = fake_env[value->Length / 2];
    return 0;
}
''' + helper + r'''
static void init(void)
{
    UNICODE_STRING name, value;
    WCHAR buffer[2];
    madeira_heap_exec_flush = TRUE;
''' + read.replace('\n    if (madeira_heap_policy)', '') + r'''}
#define EXPECT(c, ...) do { if (!(c)) { fail++; fprintf(stderr, "EXPECT failed line %d: ", __LINE__); fprintf(stderr, __VA_ARGS__); fputc('\n', stderr); } } while (0)
int main(void)
{
    static char block[64];
    struct heap exec = { HEAP_GROWABLE | HEAP_CREATE_ENABLE_EXECUTE }, plain = { HEAP_GROWABLE };
    int fail = 0;

    fake_env = NULL; init();
    madeira_heap_flush_exec(&exec, block, 40);
    EXPECT(flushes == 1 && last_ptr == block && last_size == 40 && last_proc == (HANDLE)-1, "executable heap: flushes %d", flushes);
    madeira_heap_flush_exec(&plain, block, 40);
    EXPECT(flushes == 1, "plain heap flushed");
    madeira_heap_flush_exec(&exec, NULL, 40);
    EXPECT(flushes == 1, "NULL block flushed");
    fake_env = "0"; init();
    madeira_heap_flush_exec(&exec, block, 40);
    EXPECT(flushes == 1 && !madeira_heap_exec_flush, "MADEIRA_HEAP_EXEC_FLUSH=0 still flushes");
    fake_env = "1"; init();
    madeira_heap_flush_exec(&exec, block, 8);
    EXPECT(flushes == 2 && madeira_heap_exec_flush && last_size == 8, "=1 does not flush");
    fake_env = "00"; init();
    EXPECT(madeira_heap_exec_flush, "a two-character value turns it off");
    fake_env = ""; init();
    EXPECT(madeira_heap_exec_flush, "an empty value turns it off");
    fake_env = NULL; init();
    EXPECT(madeira_heap_exec_flush, "unset turns it off");
    printf("RESULT %s\n", fail ? "FAIL" : "OK");
    return fail ? 1 : 0;
}
'''
        c = Path(t) / 'h.c'
        c.write_text(harness)
        exe = Path(t) / 'h'
        cc = subprocess.run([os.environ.get('CC', 'cc'), '-O1', '-Wall', '-Wno-unused-function', '-Wno-unused-variable', '-fsanitize=address,undefined',
                             '-o', str(exe), str(c)], capture_output=True, text=True)
        check('the helper and the switch\'s read compile on the host (-Wall)', cc.returncode == 0 and 'warning' not in cc.stderr, cc.stderr[-2000:])
        if cc.returncode == 0:
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            check('an executable heap flushes the block it hands out; a plain heap, a NULL block and a failure flush nothing; =0 turns it off, '
                  'every other value leaves it on', run.returncode == 0 and 'RESULT OK' in run.stdout, run.stdout + run.stderr[-1500:])

        # (d) the real file compiles for i686 and x86_64 with the repo's llvm-mingw
        tc = root / 'toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin'
        if (tc / 'i686-w64-mingw32-clang').exists() and (root / 'wine/build-macos/include').is_dir():
            (Path(t) / 'ntdll').mkdir()
            shutil_target = Path(t) / 'ntdll' / 'heap.c'
            shutil_target.write_text(src)
            for tgt in ('i686', 'x86_64'):
                r = subprocess.run([str(tc / (tgt + '-w64-mingw32-clang')), '-fsyntax-only', '-O2', '-Wall', '-D__WINESRC__', '-D_NTSYSTEM_',
                                    '-DWINBASEAPI=', '-D_WIN32_WINNT=0x0A00', '-I' + str(root / 'wine/dlls/ntdll'),
                                    '-I' + str(root / 'wine/build-macos/include'), '-I' + str(root / 'wine/include'), str(shutil_target)],
                                   capture_output=True, text=True)
                check(f'heap.c compiles for {tgt}', r.returncode == 0 and ' warning' not in r.stderr, r.stderr[-1500:])
        else:
            print('note: no llvm-mingw or generated headers in this tree; the compile runs in the full tree')

# (e) the build
wf = (root / 'build/obj/build-definition.txt').read_text()
check('the build runs this check', 'python3 tests/host/check-heap-exec-flush.py' in wf)
print('PASS' if ok else 'FAIL')
raise SystemExit(0 if ok else 1)
