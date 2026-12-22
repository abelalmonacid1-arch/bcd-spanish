#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The [guest-log] mirror in the wine submodule's dlls/ntdll/unix/file.c remembers its last 16 lines, keeps a JVM fatal-error report
and reads console.txt (round 660, M032; log only).

Checks: (a) the build runs this check; (b) file.c carries the 16-line memory; (c) the whole mirror (the guest-log-test region of file.c)
is compiled on the host (-Wall, AddressSanitizer) and driven with real files: an exception and its stack line written three times
alternately come out once each; the lines after a JVM fatal-error header are kept in the keyword mode though they hold none of the
words; console.txt is mirrored and settings.txt is not.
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
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + str(detail)) if (detail and not cond) else ''))
    ok = ok and bool(cond)


wf = (root / 'build/obj/build-definition.txt').read_text()
check('the build runs this check', 'python3 tests/host/check-guest-log-ring.py' in wf)

real = root / 'wine/dlls/ntdll/unix/file.c'
if not real.is_file():
    print('SKIP: no wine sources (check out the submodule)')
    print('PASS' if ok else 'FAIL')
    raise SystemExit(0 if ok else 1)

src = real.read_text()
check('file.c: the mirror remembers its last 16 lines',
      'static unsigned long long recent_hash[16], file_hashes[8];   /* madeira-bcd: [guest-log] ring of 16' in src)

with tempfile.TemporaryDirectory(prefix='bcd-guest-log-ring-') as td:
    t = Path(td)
    region = src[src.index('/* guest-log-test:begin'):src.index('/* guest-log-test:end */')]
    harness = r'''
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>
typedef unsigned short WCHAR;
typedef struct { unsigned short Length, MaximumLength; WCHAR *Buffer; } UNICODE_STRING;
typedef struct { UNICODE_STRING ImagePathName; } RTL_USER_PROCESS_PARAMETERS;
typedef struct { RTL_USER_PROCESS_PARAMETERS *ProcessParameters; } PEB;
typedef struct { PEB *Peb; } TEB;
static RTL_USER_PROCESS_PARAMETERS pp_;
static PEB peb_ = { &pp_ };
static TEB teb_ = { &peb_ };
#define NtCurrentTeb() (&teb_)
static unsigned int GetCurrentThreadId(void) { return 0x24; }
''' + region + r'''
static void put( int fd, const char *s ) { ios_guest_log_mirror( fd, s, (unsigned)strlen( s ) ); }
static int open_file( const char *dir, const char *name )
{
    char p[512];
    snprintf( p, sizeof(p), "%s/%s", dir, name );
    return open( p, O_CREAT | O_TRUNC | O_WRONLY, 0644 );
}
int main( int argc, char **argv )
{
    int log = open_file( argv[1], "Player.log" ), con = open_file( argv[1], "console.txt" ), hs = open_file( argv[1], "hs_err_pid42.log" );
    int txt = open_file( argv[1], "settings.txt" ), k;
    (void)argc;
    for (k = 0; k < 3; k++) put( log, "NullReferenceException: Object reference not set\n  at Interaction_Follower.Update ()\n" );
    put( hs, "# A fatal error has been detected by the Java Runtime Environment:\n#\n#  EXCEPTION_ACCESS_VIOLATION (0xc0000005) at pc=0x780ba14ba8\n"
             "# Problematic frame:\n# j  zombie.core.Core.something()\n" );
    put( con, "LOG  : General, 1731000000000> error: something broke\n" );
    put( txt, "error in a text file that is not a log\n" );
    return 0;
}
'''
    hc = t / 'm.c'
    hc.write_text(harness)
    mexe = t / 'm'
    cc = subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wno-unused-function', '-fsanitize=address,undefined', '-o', str(mexe), str(hc)],
                        capture_output=True, text=True)
    check('the whole mirror compiles on the host (-Wall, AddressSanitizer, no warning)', cc.returncode == 0 and 'warning' not in cc.stderr, cc.stderr[-2000:])
    if cc.returncode == 0:
        def run(mode):
            d = tempfile.mkdtemp(dir=t)
            env = {k: v for k, v in os.environ.items() if not k.startswith('MADEIRA_GUEST_LOG')}
            if mode:
                env['MADEIRA_GUEST_LOG'] = mode
            r = subprocess.run([str(mexe), d], capture_output=True, text=True, env=env)
            check(f'the run ends cleanly (mode {mode or "default"}, AddressSanitizer)', r.returncode == 0, r.stderr[-1500:])
            return r.stderr.splitlines()
        lines = run('')
        body = [re.sub(r'^\[guest-log\] #\d+ tid=0024 ', '', l) for l in lines if re.match(r'\[guest-log\] #\d+', l)]
        check('keyword mode: the exception written three times between its stack lines comes out once',
              body.count('NullReferenceException: Object reference not set') == 1, body)
        check('keyword mode: the lines after a JVM fatal-error header are kept, though they hold none of the words',
              '# Problematic frame:' in body and '# j  zombie.core.Core.something()' in body, body)
        check('console.txt is mirrored (and named once), settings.txt is not',
              'LOG  : General, 1731000000000> error: something broke' in body and not any('not a log' in l for l in body)
              and any(l.startswith('[guest-log] file ') and l.endswith('/console.txt') for l in lines), lines)
        lines = run('all')
        body = [re.sub(r'^\[guest-log\] #\d+ tid=0024 ', '', l) for l in lines if re.match(r'\[guest-log\] #\d+', l)]
        check('every-line mode: the alternating pair comes out once each (the one-line memory printed it three times)',
              body.count('NullReferenceException: Object reference not set') == 1 and body.count('  at Interaction_Follower.Update ()') == 1, body)

print('PASS' if ok else 'FAILED: guest-log ring')
sys.exit(0 if ok else 1)
