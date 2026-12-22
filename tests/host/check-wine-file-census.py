#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[file-census] in wine/dlls/ntdll/unix/file.c: ten-second windows of Wine's file lookups (log only).

Counter-Strike: Source (QJKJZJ, RQ8CSF) stalls in a CreateFileA storm. find_file_in_dir is wrapped (timing, a miss count) and
lookup_unix_name's whole-path shortcut, the exact-name shortcut, directory scans and the entries they read are counted.

Checks: every lookup returns what upstream Wine returns (the wrapper passes the inner result through, the counters sit beside upstream's
statements, which are otherwise unchanged against the imported upstream Wine source, the case-sensitivity call keeps its short-circuit);
the census helper compiled on the host with a fake clock: a window of 250 lookups prints one line with the counts and the slowest path, a
window of 100 prints nothing, the off switch skips everything, 60 lines at most; CI runs this check.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + detail) if (detail and not cond) else ''))
    ok = ok and bool(cond)


MARKER = 'madeira-bcd: [file-census]'
wine = root / 'wine'
src = (wine / 'dlls/ntdll/unix/file.c').read_text()
h0 = src.index('#ifdef WINE_IOS\n/* ' + MARKER)
h1 = src.index('#define find_file_in_dir madeira_fc_find_inner\n#endif\n', h0) + len('#define find_file_in_dir madeira_fc_find_inner\n#endif\n')
HELPER = src[h0:h1]
import_commit = subprocess.run(['git', '-C', str(wine), 'log', '-1', '--format=%H', '--grep', '^Import upstream Wine', 'HEAD'],
                               capture_output=True, text=True, check=True).stdout.strip()
upstream = subprocess.run(['git', '-C', str(wine), 'show', import_commit + ':dlls/ntdll/unix/file.c'],
                          capture_output=True, text=True, check=True).stdout

check('the wrapper returns what the original returns, and calls it directly when the census is off',
      'status = madeira_fc_find_inner( root_fd, unix_name, pos, name, length, check_case );\n    madeira_fc_note( status, t0, unix_name );\n    return status;' in HELPER
      and 'if (!madeira_fc_on()) return madeira_fc_find_inner( root_fd, unix_name, pos, name, length, check_case );' in HELPER)
check('the original function becomes the inner one through a macro around its own definition only',
      src[h1:].startswith('\nstatic NTSTATUS find_file_in_dir( int root_fd, char *unix_name, int pos, const WCHAR *name, int length,\n'
                          '                                  BOOLEAN check_case )\n{\n    WCHAR buffer[MAX_DIR_ENTRY_LEN];\n'
                          '#ifdef WINE_IOS\n#undef find_file_in_dir\n#endif\n'))
for name, counter, before, after in (
        ('the shortcut', 'madeira_fc.shortcut_hits', '        unix_name[pos + ret] = 0;\n',
         '    if (check_case) goto not_found;  /* we want an exact match */'),
        ('the scan', 'madeira_fc.scans, 1', '#endif /* VFAT_IOCTL_READDIR_BOTH */\n', '    if (!(dir = fdopendir( fd )))'),
        ('the readdir loop', 'madeira_fc.entries, 1', "    unix_name[pos - 1] = '/';\n",
         '        ret = ntdll_umbstowcs( de->d_name, strlen(de->d_name), buffer, MAX_DIR_ENTRY_LEN );'),
        ('the whole-path shortcut', 'madeira_fc.full_tries', "        for (p = unix_name + pos ; *p; p++) if (*p == '\\\\') *p = '/';\n",
         '            if (disposition == FILE_CREATE) return STATUS_OBJECT_NAME_COLLISION;')):
    at = src.index(counter, h1)
    new = src[src.rindex(before, 0, at):src.index(after, at) + len(after)]
    stripped = '\n'.join(l for l in new.split('\n') if MARKER not in l and l.strip() not in ('#ifdef WINE_IOS', '#endif'))
    stripped = stripped.replace('        if (!fstatat( root_fd, unix_name, &st, 0 ))\n        {\n            return STATUS_SUCCESS;\n        }',
                                '        if (!fstatat( root_fd, unix_name, &st, 0 )) return STATUS_SUCCESS;')
    check(f'{name}: only counters added (upstream\'s statements are unchanged)', stripped in upstream, stripped)
check('the case-sensitivity call keeps its short-circuit (called only for a name that is not 8.3)',
      '#ifdef WINE_IOS\n    if (!is_name_8_dot_3 && !(madeira_fc_case = get_dir_case_sensitivity( root_fd, unix_name ))) goto not_found;' in src
      and '#else\n    if (!is_name_8_dot_3 && !get_dir_case_sensitivity( root_fd, unix_name )) goto not_found;\n#endif' in src)

helper = HELPER.replace('#include <mach/mach_time.h>\n', '').replace('#ifdef WINE_IOS\n', '', 1)
helper = helper[:helper.rindex('#define find_file_in_dir madeira_fc_find_inner')]
harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int NTSTATUS; typedef unsigned short WCHAR; typedef unsigned char BOOLEAN;
typedef struct { unsigned int numer, denom; } mach_timebase_info_data_t;
static unsigned long long now_ns;
static unsigned long long mach_absolute_time(void) { return now_ns; }
static void mach_timebase_info(mach_timebase_info_data_t *t) { t->numer = 1; t->denom = 1; }
static int inner_calls;
''' + helper + r'''
static NTSTATUS madeira_fc_find_inner( int root_fd, char *unix_name, int pos, const WCHAR *name, int length, BOOLEAN check_case )
{
    inner_calls++; now_ns += 1000;                      /* 1 us per lookup */
    if (length == 7) now_ns += 4000000;                 /* one slow lookup: 4 ms */
    return length == 3 ? 0xc0000034 : 0;                /* length 3: a miss */
}
int main(int argc, char **argv)
{
    char path[] = "/var/mobile/Containers/Data/Application/X/Documents/wine/drive_c/Steam/steamapps/common/cstrike/maps/de_dust2.bsp";
    int i, w;
    if (argc > 1) setenv("MADEIRA_FILE_CENSUS", "0", 1);
    now_ns = 1;
    for (w = 0; w < 64; w++)
    {
        int n = w == 1 ? 100 : 250;
        for (i = 0; i < n; i++) find_file_in_dir(0, path, 0, 0, i == 5 ? 7 : (i % 10 == 0 ? 3 : 4), 0);
        madeira_fc.full_tries += 2; madeira_fc.scans += 1; madeira_fc.entries += 40;
        now_ns += 10000000000ULL;                          /* the window is over */
        find_file_in_dir(0, path, 0, 0, 4, 0);             /* the next lookup prints the window */
    }
    fprintf(stderr, "inner=%d\n", inner_calls);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    c = Path(tmp) / 't.c'
    c.write_text(harness)
    exe = Path(tmp) / 't'
    cc = subprocess.run([os.environ.get('CC', 'cc'), '-O1', '-Wall', '-Wno-unused-function', '-o', str(exe), str(c)], capture_output=True, text=True)
    check('the census helper compiles on the host (-Wall)', cc.returncode == 0 and 'warning' not in cc.stderr, cc.stderr[-2000:])
    if cc.returncode == 0:
        out = subprocess.run([str(exe)], capture_output=True, text=True).stderr
        lines = [l for l in out.splitlines() if l.startswith('[file-census]')]
        # the lookup that ends a window is counted in it (250 + 1)
        check('a window of 250 lookups prints one line with the counts, the share of the window and the slowest path',
              lines and 'component-lookups=251' in lines[0] and 'misses=25' in lines[0] and 'scans=1' in lines[0] and 'entries-scanned=40' in lines[0]
              and 'full-path-tries=2' in lines[0] and 'slowest=4.' in lines[0] and lines[0].endswith('maps/de_dust2.bsp') and 'case-sensitive=-1' in lines[0],
              '\n'.join(lines[:2]))
        check('a window of 100 lookups prints nothing, and 60 lines at most are printed in all', len(lines) == 60, str(len(lines)))
        off = subprocess.run([str(exe), 'off'], capture_output=True, text=True).stderr
        check('MADEIRA_FILE_CENSUS = 0: every lookup still runs, nothing is printed',
              '[file-census]' not in off and 'inner=' in off and off.split('inner=')[1].strip() == out.split('inner=')[1].strip(), off[-200:])

wf = (root / 'build/obj/build-definition.txt').read_text()
check('CI runs this check', 'python3 tests/host/check-wine-file-census.py' in wf)
print('PASS' if ok else 'FAIL')
raise SystemExit(0 if ok else 1)
