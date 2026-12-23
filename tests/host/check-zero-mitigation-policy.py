#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 Russell Barton: code taken from https://github.com/thebcd69/bcd-games (pull request #46 by rbarton124)
# under GPL-3.0-or-later with the Madeira Converter Exception and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""env.MADEIRA_ZERO_MITIGATION_POLICY: Wine's GetProcessMitigationPolicy zeroes the caller's buffer; opt-in; no Wine runs.

Glyphica: Typing Survival (Steam 2400160, neosphere.exe: the Sphere engine neoSphere with ChakraCore.dll; 777YHV and JAHWGD, one start, build
592, iPad16,3) ends 0.8 s after Wine starts with exit c0000602, STATUS_FAIL_FAST_EXCEPTION, before the game's own code runs. The unwinder's
frames are ChakraCore.dll's static constructor GlobalSecurityPolicy (lib/Common/Core/GlobalSecurityPolicy.cpp): it loads
api-ms-win-core-memory-l1-1-3.dll, calls GetProcessMitigationPolicy( ProcessControlFlowGuardPolicy = 7, &local, 4 ) and returns the bit
`EnableControlFlowGuard` of that local, which it never cleared; when the bit is set it looks up SetProcessValidCallTargets (the Wine fork's
kernelbase.spec has it only as a commented stub) and calls RaiseFailFastException( NULL, NULL, FAIL_FAST_GENERATE_EXCEPTION_ADDRESS ). The
log shows the call ("fixme:process:GetProcessMitigationPolicy (FFFFFFFFFFFFFFFF, 7, 000000702580F2F8, 4): stub") and, on the next line, the
unhandled exception. Wine's stub answers TRUE and writes nothing: the answer is whatever the stack held.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + detail) if (detail and not cond) else ''))
    ok = ok and bool(cond)


def sh(*args, cwd=None):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ''


# ---------------------------------------------------------------- the Wine fork
pinned = ''
m = re.match(r'160000 commit ([0-9a-f]{40})\twine$', sh('git', 'ls-tree', 'HEAD', 'wine', cwd=root))
if m:
    pinned = m.group(1)
candidates = []
if os.environ.get('BCD_WINE_SRC'):
    candidates.append(Path(os.environ['BCD_WINE_SRC']).expanduser())
candidates += [root / 'wine', Path('~/madeira-bcd/wine').expanduser()]
wine = None
for c in candidates:
    if (c / 'dlls/kernelbase/process.c').is_file():
        wine = c
        break


def extract(src, name):
    """The text of a top-level function (and the comment block right above it) from its first line to the closing brace at column 0."""
    m = re.search(r'^(?:static )?(?:BOOL|DWORD)\s+(?:WINAPI\s+)?(?:/\*[^*]*\*/\s+)?%s\s*\(.*?^}\n' % re.escape(name), src, re.S | re.M)
    return m.group(0) if m else ''


HARNESS = r'''
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <wchar.h>
typedef int BOOL;
typedef unsigned int DWORD;
typedef long LONG;
typedef unsigned short WCHAR;      /* the harness compiles with -fshort-wchar: L"..." is 16 bit, as in the PE */
typedef void *HANDLE;
typedef unsigned long SIZE_T;
typedef int PROCESS_MITIGATION_POLICY;
#define WINAPI
#define TRUE 1
#define FALSE 0
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define FIXME(...) do { } while (0)

static DWORD last_error = 5;
static const char *env_value;       /* what MADEIRA_ZERO_MITIGATION_POLICY is in this run; NULL: unset */
static DWORD GetLastError(void) { return last_error; }
static void SetLastError(DWORD e) { last_error = e; }
static DWORD GetEnvironmentVariableW(const WCHAR *name, WCHAR *buf, DWORD size)
{
    static const WCHAR want[] = L"MADEIRA_ZERO_MITIGATION_POLICY";
    size_t i, n;
    for (i = 0; want[i]; i++) if (name[i] != want[i]) { last_error = 203; return 0; }
    if (name[i]) { last_error = 203; return 0; }
    if (!env_value) { last_error = 203; return 0; }          /* ERROR_ENVVAR_NOT_FOUND, as the real call sets it */
    n = strlen(env_value);
    if (n + 1 > size) return (DWORD)(n + 1);
    for (i = 0; i < n; i++) buf[i] = (unsigned char)env_value[i];
    buf[n] = 0;
    return (DWORD)n;
}

//SOURCE//

int main(int argc, char **argv)
{
    unsigned char buf[40];
    size_t length = (size_t)atoi(argv[2]);
    int null_buffer = argc > 3 && !strcmp(argv[3], "null");
    int r, i, touched = 0, zeroed_to = 0;

    env_value = strcmp(argv[1], "UNSET") ? (!strcmp(argv[1], "EMPTY") ? "" : argv[1]) : NULL;
    memset(buf, 0xA5, sizeof(buf));
    last_error = 5;
    r = GetProcessMitigationPolicy((HANDLE)-1, 7, null_buffer ? NULL : buf, length);
    for (i = 0; i < (int)sizeof(buf); i++) { if (buf[i] != 0xA5) touched++; if (buf[i] == 0 && zeroed_to == i) zeroed_to = i + 1; }
    printf("ret=%d touched=%d zeroed_prefix=%d last_error=%u\n", r, touched, zeroed_to, last_error);
    return 0;
}
'''

if wine is None:
    print('skip the Wine source is not at hand (set BCD_WINE_SRC to a checkout of the Wine fork)')
else:
    head = sh('git', 'rev-parse', 'HEAD', cwd=wine)
    src = (wine / 'dlls/kernelbase/process.c').read_text()
    stub = extract(src, 'GetProcessMitigationPolicy')
    if pinned and head != pinned:
        print('skip the Wine tree %s is at %s, this checkout pins %s' % (wine, head[:12] or '?', pinned[:12]))
    else:
        helper = extract(src, 'zero_mitigation_policy_enabled')
        check('Wine: GetProcessMitigationPolicy and its helper are there', bool(stub) and bool(helper))
        cc = shutil.which('cc') or shutil.which('clang') or shutil.which('gcc')
        if not cc or not helper or not stub:
            check('a C compiler is at hand for the harness', bool(cc))
        else:
            with tempfile.TemporaryDirectory() as d:
                c = Path(d) / 'h.c'
                exe = Path(d) / 'h'
                text = HARNESS.replace('//SOURCE//', helper + '\n' + stub)
                c.write_text(text)
                r = subprocess.run([cc, '-O1', '-fshort-wchar', '-Wno-unused-function', '-Wno-unused-parameter', '-o', str(exe), str(c)],
                                   capture_output=True, text=True)
                check('the extracted functions compile on the host', r.returncode == 0, r.stderr[-1500:])
                if r.returncode == 0:
                    def run(value, length, *extra):
                        # a fresh process per case: the helper caches the first answer
                        out = subprocess.run([str(exe), value, str(length)] + list(extra), capture_output=True, text=True).stdout.strip()
                        return dict(kv.split('=') for kv in out.split()) if out else {}
                    for value in ('UNSET', '0', 'EMPTY', '11', '2', 'yes', 'true', '01', ' 1', '1 '):
                        res = run(value, 4)
                        check('off (%s): the buffer is not touched and the answer is TRUE' % value,
                              res.get('ret') == '1' and res.get('touched') == '0', str(res))
                    for length in (1, 4, 8, 16):
                        res = run('1', length)
                        check('on (1): a %d-byte buffer is zeroed, nothing after it, the answer is TRUE' % length,
                              res.get('ret') == '1' and res.get('touched') == str(length) and res.get('zeroed_prefix') == str(length), str(res))
                    for length in (0, 17, 40):
                        res = run('1', length)
                        check('on (1): a length of %d leaves the buffer alone' % length, res.get('ret') == '1' and res.get('touched') == '0', str(res))
                    res = run('1', 4, 'null')
                    check('on (1): a NULL buffer is not written (and does not crash)', res.get('ret') == '1', str(res))
                    res = run('1', 4)
                    check('on (1): the last error is the caller\'s own (5), the variable lookup does not leave ERROR_ENVVAR_NOT_FOUND',
                          res.get('last_error') == '5', str(res))
                    res = run('UNSET', 4)
                    check('off (unset): the last error is the caller\'s own (5)', res.get('last_error') == '5', str(res))
        print('  (Wine tree %s at %s)' % (wine, head[:12]))

print('PASS' if ok else 'FAIL')
sys.exit(0 if ok else 1)
