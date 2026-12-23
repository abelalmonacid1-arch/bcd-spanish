#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[winios-tree] names the text of a Static or Button child (night round 2026-11-11, G6 S9; Surviving Mars 34BEY6, a 64-bit "Error" box).

A 64-bit program's message box left no text in the log: [win-name] reads a window's text when the window is positioned (a dialog sets its controls'
text afterwards, so the Static's line is empty) and [msgbox-origin] exists only for 32-bit programs (the 64-bit user32.dll is a committed binary). The
window-tree dump (every few seconds while a window is up) printed class, style and rect of a child but not its text.
"""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


drv = (root / "build/win32u-unix/driver_ios.c").read_text()
helper = drv[drv.index("static void winios_tree_child_text("):]
helper = helper[:helper.index("\n}\n") + 3]
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    harness = r'''
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
typedef unsigned short WCHAR;
typedef void *HWND;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
static int asked;
static const WCHAR *stub_text; static int stub_len;
static int NtUserInternalGetWindowText( HWND hwnd, WCHAR *buf, int count )
{
    asked++;
    if (stub_len <= 0) return stub_len;
    if (stub_len > count) stub_len = count;
    memcpy(buf, stub_text, stub_len * sizeof(WCHAR));
    return stub_len;
}
@HELPER@
int main(int argc, char **argv)
{
    char out[100];
    WCHAR w[300];
    int mode = atoi(argv[2]), i;
    memset(out, 'x', sizeof(out));
    for (i = 0; i < 300; i++) w[i] = 'A' + (i % 26);
    switch (mode)
    {
    case 0: { const char *s = "Could not initialise."; for (i = 0; s[i]; i++) w[i] = (unsigned char)s[i]; stub_text = w; stub_len = i; break; }
    case 1: w[0] = 'a'; w[1] = 0x20ac; w[2] = 7; w[3] = 'z'; stub_text = w; stub_len = 4; break;
    case 2: stub_text = w; stub_len = 250; break;       /* longer than the buffer: the stub returns the buffer's count */
    case 3: stub_text = w; stub_len = 0; break;
    case 4: stub_text = w; stub_len = -1; break;
    }
    winios_tree_child_text((HWND)1, argv[1], out, sizeof(out));
    printf("asked=%d len=%d text=%s\n", asked, (int)strlen(out), out);
    return 0;
}
'''.replace("@HELPER@", helper)
    (t / "h.c").write_text(harness)
    b = subprocess.run([shutil.which("cc"), "-std=gnu11", "-Wall", "-o", str(t / "h"), str(t / "h.c")], capture_output=True, text=True)
    check("the real helper compiles on the host with a stub for NtUserInternalGetWindowText", b.returncode == 0, b.stderr[-1500:])
    if b.returncode == 0:
        def run(cls, mode):
            return subprocess.run([str(t / "h"), cls, str(mode)], capture_output=True, text=True).stdout.strip()
        check("a Static gives its text", run("Static", 0) == "asked=1 len=21 text=Could not initialise.", run("Static", 0))
        check("a Button gives its text too", run("Button", 0) == "asked=1 len=21 text=Could not initialise.", run("Button", 0))
        for cls in ("Edit", "ComboBox", "SysListView32", "Chrome_RenderWidgetHostHWND", "", "Static2"):
            check("class '%s' is not asked at all (nothing a player types, nothing of a game's own control)" % cls, run(cls, 0) == "asked=0 len=0 text=", run(cls, 0))
        check("non-printable and non-ASCII characters show as '?'", run("Static", 1) == "asked=1 len=4 text=a??z", run("Static", 1))
        o = run("Static", 2)
        check("a long text is cut at 99 characters (the buffer is 100)", o.startswith("asked=1 len=99 text=ABCDEFGHIJKLMNOPQRSTUVWXYZ") , o)
        check("an empty text and a failed read give an empty string", run("Static", 3) == "asked=1 len=0 text=" and run("Static", 4) == "asked=1 len=0 text=",
              (run("Static", 3), run("Static", 4)))

print("PASS: winios-tree child text" if ok else "FAIL: winios-tree child text")
sys.exit(0 if ok else 1)
