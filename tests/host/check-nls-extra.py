#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_NLS_EXTRA: Wine's extra code page tables, visible only to a game that asks (build 591); no Wine runs.

Sword and Fairy 3 (6FW5J5, build 580) asks for the Simplified-Chinese ANSI code page ("[nls-getptr] type=11 id=936"); BCD's nls
folder holds only c_1252, c_437, c_20127 and c_28591, NtGetNlsSectionPtr (build/ntdll-unix/env_ios.c) answers
STATUS_OBJECT_NAME_NOT_FOUND, GetCPInfo(936) fails and the game's own code then reads the NULL page. Windows (and Wine on Linux) always
has the table. Working sessions ask for such pages too and run without them (every BCD Dock session's Steam client asks for 932; 12
games ran without a 1254 / 1251 / 1256 table), so the tables are NOT put next to the others:

  - get_nls_file_path() in env_ios.c looks there only when env.MADEIRA_NLS_EXTRA is exactly "1" and nls/ has no table of that name;
    unset (or anything else) the path is the one it always was and the request fails as before;
  - the hook is cut out of env_ios.c and compiled on the host (the real source file; NLS_ENV_IOS points the check at another copy).
"""
from pathlib import Path
import os
import struct
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what)
    ok = ok and bool(cond)


# ---- the data ----------------------------------------------------------------------------------------------------------------
PAGES = [874, 932, 936, 949, 950, 1250, 1251, 1253, 1254, 1255, 1256, 1257, 1258]
nls = root / 'app/Madeira/nls'
extra = nls / 'extra'
bad = []
for n in PAGES:
    f = extra / ('c_%d.nls' % n)
    if not f.exists():
        bad.append((n, 'missing'))
        continue
    d = f.read_bytes()
    off, cp, maxchar = struct.unpack_from('<HHH', d, 0)
    if off != 0x0d or cp != n or maxchar != (2 if n in (932, 936, 949, 950) else 1) or len(d) < 0x1000:
        bad.append((n, off, cp, maxchar, len(d)))
check('each file is a code page table of its own number (header: offset 0x0d, CodePage, MaximumCharacterSize 1, or 2 for the DBCS pages)', not bad)
wine = Path(os.environ.get('WINE_SRC') or (root / 'wine'))
if (wine / 'nls/c_936.nls').exists():
    check('each file is byte for byte Wine\'s own nls/c_N.nls (nothing derived, nothing renamed)',
          all((extra / ('c_%d.nls' % n)).exists() and (extra / ('c_%d.nls' % n)).read_bytes() == (wine / ('nls/c_%d.nls' % n)).read_bytes() for n in PAGES))
else:
    print('note SKIPPED: no Wine sources here (set WINE_SRC); the files are not compared with Wine\'s nls/')

# ---- the hook in env_ios.c ---------------------------------------------------------------------------------------------------
env_ios = Path(os.environ.get('NLS_ENV_IOS') or (root / 'build/ntdll-unix/env_ios.c'))
src = env_ios.read_text()
hooked = 'MADEIRA_NLS_EXTRA' in src


def func(name):
    i = src.index('static char *%s(' % name)
    return src[i:src.index('\n}\n', i) + 3]


if not hooked:
    check('env_ios.c has the MADEIRA_NLS_EXTRA hook', False)
else:
    harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
typedef unsigned int UINT;
enum nls_section_type { NLS_SECTION_SORTKEYS = 9, NLS_SECTION_CASEMAP = 10, NLS_SECTION_CODEPAGE = 11, NLS_SECTION_NORMALIZE = 12 };
enum { NormalizationC = 0x1, NormalizationD = 0x2, NormalizationKC = 0x5, NormalizationKD = 0x6 };
static const char *build_dir, *data_dir;
@FUNCS@
static void show(const char *label, UINT type, UINT id)
{
    char *p = get_nls_file_path( type, id );
    printf( "%s=%s\n", label, p ? p : "(null)" );
    free( p );
}
int main(int argc, char **argv)
{
    unsigned i;
    data_dir = argv[1]; build_dir = NULL;
    char *available = nls_extra_candidate( data_dir, "c_936" );
    char *absent = nls_extra_candidate( data_dir, "c_10000" );
    printf( "candidate936=%s\ncandidate10000=%s\n", available ? "available" : "unavailable", absent ? "available" : "unavailable" );
    free( available );
    free( absent );
    show( "cp1252", NLS_SECTION_CODEPAGE, 1252 );
    show( "cp437", NLS_SECTION_CODEPAGE, 437 );
    show( "cp936", NLS_SECTION_CODEPAGE, 936 );
    show( "cp932", NLS_SECTION_CODEPAGE, 932 );
    show( "cp1254", NLS_SECTION_CODEPAGE, 1254 );
    show( "cp999", NLS_SECTION_CODEPAGE, 999 );
    show( "casemap", NLS_SECTION_CASEMAP, 0 );
    show( "sortkeys", NLS_SECTION_SORTKEYS, 0 );
    show( "nfc", NLS_SECTION_NORMALIZE, NormalizationC );
    show( "idna", NLS_SECTION_NORMALIZE, 13 );
    for (i = 0; i < 40; i++) { char *p = get_nls_file_path( NLS_SECTION_CODEPAGE, 936 ); free( p ); }
    return 0;
}
'''.replace('@FUNCS@', func('nls_extra_candidate') + '\n' + func('nls_extra_path') + '\n' + func('get_nls_file_path'))
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        d = tmp / 'app'
        (d / 'nls/extra').mkdir(parents=True)
        for n in ('c_1252', 'c_437', 'l_intl', 'sortdefault', 'normnfc'):
            (d / 'nls' / (n + '.nls')).write_bytes(b'x')
        for n in ('c_936', 'c_932', 'c_1254', 'c_1252'):      # c_1252 twice: the one in nls/ must win
            (d / 'nls/extra' / (n + '.nls')).write_bytes(b'x')
        c = tmp / 't.c'
        c.write_text(harness)
        exe = tmp / 't'
        cc = subprocess.run(['cc', '-O2', '-Wall', '-Wno-unused-function', '-o', str(exe), str(c)], capture_output=True, text=True)
        check('the lookup functions compile on the host (the real source of env_ios.c)', cc.returncode == 0)
        if cc.returncode:
            print(cc.stderr)
        else:
            def run(value):
                env = {k: v for k, v in os.environ.items() if k != 'MADEIRA_NLS_EXTRA'}
                if value is not None:
                    env['MADEIRA_NLS_EXTRA'] = value
                r = subprocess.run([str(exe), str(d)], capture_output=True, text=True, env=env)
                return dict(l.split('=', 1) for l in r.stdout.splitlines()), r.stderr
            base = str(d / 'nls')
            same = {k: base + '/' + v for k, v in (('cp1252', 'c_1252.nls'), ('cp437', 'c_437.nls'), ('cp936', 'c_936.nls'),
                    ('cp932', 'c_932.nls'), ('cp1254', 'c_1254.nls'), ('cp999', 'c_999.nls'), ('casemap', 'l_intl.nls'),
                    ('sortkeys', 'sortdefault.nls'), ('nfc', 'normnfc.nls'), ('idna', 'normidna.nls'))}
            same.update(candidate936='available', candidate10000='unavailable')
            for value in (None, '', '0', 'yes', '11', ' 1', '1 '):
                got, err = run(value)
                check('switch %s: every path is the one it always was, and nothing is logged' % ('unset' if value is None else repr(value)),
                      got == same and err == '')
            got, err = run('1')
            want = dict(same)
            want.update({'cp936': base + '/extra/c_936.nls', 'cp932': base + '/extra/c_932.nls', 'cp1254': base + '/extra/c_1254.nls'})
            check('switch 1: 936, 932 and 1254 come from nls/extra', all(got[k] == want[k] for k in ('cp936', 'cp932', 'cp1254')))
            check('switch 1: a table nls/ has (1252, 437) stays where it is, even with a copy in nls/extra', got['cp1252'] == want['cp1252'] and got['cp437'] == want['cp437'])
            check('switch 1: a page nowhere (999) keeps the path that fails, as before; case map, sort keys and normalisation are untouched',
                  all(got[k] == want[k] for k in ('cp999', 'casemap', 'sortkeys', 'nfc', 'idna')))
            lines = [l for l in err.split('\n') if l]
            check('switch 1: 43 requests for extra tables log 16 [nls-extra] lines at most (%d), each naming the file' % len(lines),
                  0 < len(lines) <= 16 and all(l.startswith('[nls-extra] c_') and 'MADEIRA_NLS_EXTRA=1' in l for l in lines))

print('PASS: extra code page tables' if ok else 'FAILED: extra code page tables')
sys.exit(0 if ok else 1)
