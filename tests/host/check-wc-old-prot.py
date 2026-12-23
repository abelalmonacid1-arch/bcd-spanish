#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_PROTECT_WRITECOPY_AS_RW: VirtualProtect reports PAGE_READWRITE for the data page a 32-bit program writes (V8's flag freeze); no Wine runs.

Battle.net (builds 594 and 596, the owner's iPhone18,2): the launcher's window spins for ever because its Chromium 108.0.5359.125 renderers
(`Battle.net.exe --type=renderer`, 32-bit, Blizzard's own libcef.dll) end on an int3 at guest 0x6de800e1 = libcef.dll+0x16d00e1, 9 times in 12.
The public CEF 108.4.13 libcef.dll (the only windows32 build of this Chromium; its PDB is in the release_symbols archive) holds the same V8:
at RVA 0x16a89a0 (0x27700 bytes earlier than Blizzard's 0x16d00a0) is v8::base::OS::SetDataReadOnly, whose second `int3; ud2` is
`CHECK_EQ(PAGE_READWRITE, old_protection)` after `CHECK(VirtualProtect(address, size, PAGE_READONLY, &old_protection))`, called by V8's
FlagList::FreezeFlags() on v8_flags (freeze_flags_after_init, on by default). BCD's NtProtectVirtualMemory returns the page's RECORDED
protection, PAGE_WRITECOPY for a writable image section for ever; Windows reports PAGE_READWRITE once the program has written the page.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
header_path = root / 'build/ntdll-unix/ios_wc_old_prot.h'
header = header_path.read_text()
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + detail) if (detail and not cond) else ''))
    ok = ok and bool(cond)


# ---------------------------------------------------------------- a compiled truth table
cc = os.environ.get('CC', 'cc')
HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#define PAGE_NOACCESS 0x01
#define PAGE_READONLY 0x02
#define PAGE_READWRITE 0x04
#define PAGE_WRITECOPY 0x08
#define PAGE_EXECUTE 0x10
#define PAGE_EXECUTE_READ 0x20
#define PAGE_EXECUTE_READWRITE 0x40
#define PAGE_EXECUTE_WRITECOPY 0x80
#define PAGE_GUARD 0x100
#define PAGE_NOCACHE 0x200
#define PAGE_WRITECOMBINE 0x400
'''
MAIN = r'''
int main(int argc, char **argv)
{
    if (argc > 1 && !strcmp(argv[1], "enabled")) { printf("enabled=%d\n", ios_wc_old_prot_enabled()); return 0; }
    static const unsigned prots[] = { 0, 1, 2, 4, 8, 0x10, 0x20, 0x40, 0x80, 0x102, 0x104, 0x108, 0x202, 0x204, 0x208, 0x402, 0x404, 0x408, 0x110, 0x120, 0x140, 0x180 };
    unsigned n = sizeof(prots) / sizeof(prots[0]), i, j, img, wow, en, changed_total = 0, rows = 0;

    for (i = 0; i < n; i++)
        for (j = 0; j < n; j++)
            for (img = 0; img < 2; img++)
                for (wow = 0; wow < 2; wow++)
                    for (en = 0; en < 2; en++)
                    {
                        int changed = 77;
                        unsigned old = prots[i], nw = prots[j];
                        unsigned r = ios_wc_old_prot_report( old, nw, (int)img, (int)wow, (int)en, &changed );
                        int want = en && wow && img && old == PAGE_WRITECOPY && nw == PAGE_READONLY;

                        rows++;
                        if (changed != want || r != (want ? PAGE_READWRITE : old))
                        {
                            printf("BAD old=%#x new=%#x img=%u wow=%u en=%u -> %#x changed=%d\n", old, nw, img, wow, en, r, changed);
                            return 1;
                        }
                        if (changed) changed_total++;
                    }
    printf("rows=%u changed=%u\n", rows, changed_total);
    return 0;
}
'''
if not shutil.which(cc):
    print('skip the compiled runs: no C compiler')
else:
    with tempfile.TemporaryDirectory(prefix='wcold-') as d:
        d = Path(d)
        (d / 'h.c').write_text(HARNESS + '#include <string.h>\n' + header + '\n' + MAIN)
        c = subprocess.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(d / 'h.c'), '-o', str(d / 'h')], capture_output=True, text=True)
        check('the production header compiles (host cc, -Wall -Wextra -Werror)', c.returncode == 0, c.stderr[-2000:])
        if c.returncode == 0:
            r = subprocess.run([str(d / 'h')], capture_output=True, text=True)
            m = re.match(r'rows=(\d+) changed=(\d+)', r.stdout)
            check('every one of %d combinations returns the old protection untouched, except old = PAGE_WRITECOPY, new = PAGE_READONLY, an image view, a 32-bit '
                  'process and the switch on, which returns PAGE_READWRITE and says so (exactly one old/new pair, 1 combination of the flags)' % (22 * 22 * 8),
                  r.returncode == 0 and m and int(m.group(1)) == 22 * 22 * 8 and int(m.group(2)) == 1, r.stdout + r.stderr)

            def enabled(**env):
                e = {k: v for k, v in os.environ.items() if k != 'MADEIRA_PROTECT_WRITECOPY_AS_RW'}
                e.update(env)
                return subprocess.run([str(d / 'h'), 'enabled'], capture_output=True, text=True, env=e).stdout.strip()
            vals = {v: enabled(MADEIRA_PROTECT_WRITECOPY_AS_RW=v) for v in ('', '0', '11', 'true', ' 1', '1 ', 'yes', '2', '1')}
            vals[None] = enabled()
            check('only the exact value 1 turns the switch on (unset, "", 0, 11, true, " 1", "1 ", yes, 2: off)',
                  vals['1'] == 'enabled=1' and all(vals[v] == 'enabled=0' for v in vals if v != '1'), str(vals))

print('PASS: MADEIRA_PROTECT_WRITECOPY_AS_RW' if ok else 'FAILED: MADEIRA_PROTECT_WRITECOPY_AS_RW')
sys.exit(0 if ok else 1)
