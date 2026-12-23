#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Round 625 (the owner's item 29; Discord cluster W: Fallout 4, Resident Evil 7, Metro Exodus, Dying Light): a game whose display mode is
"Windowed" gets a Windows window with a title bar, and in a desktop session that window can be larger than BCD's screen, so part of the
picture is off it. Once the game has drawn and its swapchain window has stayed so for 5 s, the log says so once and the session line
says for 8 s what to choose in the game (env.MADEIRA_WINDOWED_HINT = 0: the log line only). Text only.

  - app/Madeira/Winios/winios_windowed.h: the test itself, compiled here with cases.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + detail) if (detail and not cond) else ''))
    ok = ok and bool(cond)


hdr = root / 'app/Madeira/Winios/winios_windowed.h'

# --- 1. The test, compiled on the host --------------------------------------------------------------------------------------------
cc = shutil.which('cc') or shutil.which('clang') or shutil.which('gcc')
check('a C compiler is at hand', cc is not None)
if cc:
    cases = [
        # (style, window w, h, screen w, h, expected, what)
        (0x16CF0000, 1940, 1110, 1424, 656, 1, "Resident Evil 7's shape: a title-bar window of 1920x1080 on a 1424x656 screen"),
        (0x16CF0000, 1432, 690, 1424, 656, 1, "a title-bar window whose client is the screen: the frame and the bar push it past the edges"),
        (0x16000000, 1424, 656, 1424, 656, 0, 'borderless at the screen size (MGS4 after its launcher restyled the window)'),
        (0x16000000, 2560, 1440, 1424, 656, 0, 'borderless and larger: no title bar to blame (the picture is scaled, not cut)'),
        (0x16CF0000, 800, 600, 1424, 656, 0, 'a small title-bar window that fits (a launcher or a settings tool)'),
        (0x16CF0000, 1424, 656, 1424, 656, 0, 'a title-bar window exactly the screen size'),
        (0x16CF0000, 1425, 600, 1424, 656, 1, 'one pixel wider than the screen'),
        (0x16CF0000, 1000, 657, 1424, 656, 1, 'one pixel taller than the screen'),
        (0x16800000, 1940, 1110, 1424, 656, 0, 'WS_BORDER alone is not a title bar'),
        (0x16400000, 1940, 1110, 1424, 656, 0, 'WS_DLGFRAME alone is not a title bar'),
        (0x16CF0000, 0, 0, 1424, 656, 0, 'a window whose size is not known yet'),
        (0x16CF0000, 1940, 1110, 0, 0, 0, 'a screen whose size is not known'),
        (0x16CF0000, -5, 1110, 1424, 656, 0, 'a negative size'),
    ]
    body = '\n'.join('    n += check(%d, winios_window_too_big(0x%08xu, %d, %d, %d, %d), %d);' % (i, s, w, h, sw, sh, e)
                     for i, (s, w, h, sw, sh, e, _) in enumerate(cases))
    prog = f'''#include <stdio.h>
#include "{hdr}"
static int check(int i, int got, int want) {{ if (got != want) {{ printf("case %d: got %d want %d\\n", i, got, want); return 1; }} return 0; }}
int main(void) {{
    int n = 0;
{body}
    printf("%d failed\\n", n);
    return n != 0;
}}
'''
    with tempfile.TemporaryDirectory() as d:
        c = Path(d) / 't.c'
        c.write_text(prog)
        exe = Path(d) / 't'
        b = subprocess.run([cc, '-std=c99', '-Wall', '-Werror', '-o', str(exe), str(c)], capture_output=True, text=True)
        check('winios_windowed.h compiles with -Wall -Werror', b.returncode == 0, b.stderr[-800:])
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            check('the %d cases give their answers: %s' % (len(cases), '; '.join(c[6] for c in cases)), r.returncode == 0, r.stdout[-800:])

print('PASS: windowed hint' if ok else 'FAIL: windowed hint')
raise SystemExit(0 if ok else 1)
