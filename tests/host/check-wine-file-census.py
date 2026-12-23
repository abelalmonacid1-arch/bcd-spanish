#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[file-census] in wine/dlls/ntdll/unix/file.c: ten-second windows of Wine's file lookups (log only).

Counter-Strike: Source (QJKJZJ, RQ8CSF) stalls in a CreateFileA storm. The helper that wraps find_file_in_dir
(timing, a miss count) and prints the windows is compiled and run with a fake clock.
"""
from pathlib import Path
import os
import subprocess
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

print('PASS' if ok else 'FAIL')
raise SystemExit(0 if ok else 1)
