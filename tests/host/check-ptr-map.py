#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""[ptr-map] (build 646): points on a windowed game's picture go into its window (app/Madeira/Winios/winios_ptr_map.h, Winios.m).

Slime Rancher 2 (a tester's log of 2026-11-07, build 634, iPad13,16) started in a 1158x832 window at (285,184) on a 1728x1200 screen;
the game view showed that window's picture, but fingers, the pointer and the Pencil were placed on the whole screen, so the game's menu
took no click although every click and key reached its window.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        ok = False
        if detail:
            print("     " + str(detail)[:1500])


header = root / "app/Madeira/Winios/winios_ptr_map.h"

harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include "winios_ptr_map.h"
static int fails;
#define EXPECT(c, what) do { if (!(c)) { printf("FAIL %s\n", what); fails++; } } while (0)
int main(void)
{
    const int sw = 1728, sh = 1200, cx = 285, cy = 184, cw = 1158, ch = 832;   /* Slime Rancher 2's window, the tester's screen */
    int x, y, i, worst = 0, ox, oy, px, py, w, h;

    EXPECT(winios_ptr_map_wanted(sw, sh, cx, cy, cw, ch), "Slime Rancher 2's window is one points go into");
    EXPECT(!winios_ptr_map_wanted(sw, sh, 0, 0, sw, sh), "a window that covers the screen exactly maps to itself: off");
    EXPECT(winios_ptr_map_wanted(sw, sh, 0, 0, sw, sh - 30), "a full-width window with a title bar is moved into");
    EXPECT(!winios_ptr_map_wanted(sw, sh, cx, cy, 63, ch), "a window under 64 pixels wide is not");
    EXPECT(!winios_ptr_map_wanted(sw, sh, cx, cy, cw, 10), "...nor one under 64 pixels high");
    EXPECT(!winios_ptr_map_wanted(sw, sh, -32000, -32000, cw, ch), "a window parked off the screen is not shown: off");
    EXPECT(!winios_ptr_map_wanted(sw, sh, sw, 0, cw, ch), "...nor one right of the screen");
    EXPECT(!winios_ptr_map_wanted(0, 0, cx, cy, cw, ch), "no screen size yet: off");
    EXPECT(winios_ptr_map_wanted(sw, sh, -100, -50, sw + 200, sh + 100), "a window larger than the screen, partly on it: moved into");

    x = sw / 2; y = sh / 2; winios_ptr_map_apply(&x, &y, sw, sh, cx, cy, cw, ch);
    EXPECT(x == cx + cw / 2 && y == cy + ch / 2, "the picture's centre is the window's centre");
    x = 0; y = 0; winios_ptr_map_apply(&x, &y, sw, sh, cx, cy, cw, ch);
    EXPECT(x == cx && y == cy, "the picture's top-left is the client's top-left");
    x = sw - 1; y = sh - 1; winios_ptr_map_apply(&x, &y, sw, sh, cx, cy, cw, ch);
    EXPECT(x == cx + cw - 1 && y == cy + ch - 1, "the picture's last pixel is the client's last (inside the window)");
    x = 1182; y = 593; winios_ptr_map_apply(&x, &y, sw, sh, cx, cy, cw, ch);
    EXPECT(x == 285 + (1182 * 1158 + 864) / 1728 && y == 184 + (593 * 832 + 600) / 1200,
           "the tester's click at (1182,593) on the picture lands at the same place in the window");
    x = -50; y = 99999; winios_ptr_map_apply(&x, &y, sw, sh, cx, cy, cw, ch);
    EXPECT(x == cx && y == cy + ch - 1, "points outside the picture stay inside the window");

    for (i = 0; i < sw; i += 7)
    {
        ox = i; oy = (i * 7) % sh;
        px = ox; py = oy;
        winios_ptr_map_apply(&px, &py, sw, sh, cx, cy, cw, ch);
        winios_ptr_map_invert(&px, &py, sw, sh, cx, cy, cw, ch);
        if (abs(px - ox) > worst) worst = abs(px - ox);
        if (abs(py - oy) > worst) worst = abs(py - oy);
    }
    EXPECT(worst <= 2, "there and back moves a point by at most 2 pixels (one window pixel is 1.5 picture pixels)");
    x = cx - 40; y = cy - 40; winios_ptr_map_invert(&x, &y, sw, sh, cx, cy, cw, ch);
    EXPECT(x == 0 && y == 0, "a cursor left or above the window is drawn at the picture's edge");
    x = cx + cw + 40; y = cy + ch + 40; winios_ptr_map_invert(&x, &y, sw, sh, cx, cy, cw, ch);
    EXPECT(x == sw - 1 && y == sh - 1, "...right or below, at the far edge");

    winios_ptr_map_unpack(winios_ptr_map_pack(-120, 2000, 1158, 832), &x, &y, &w, &h);
    EXPECT(x == -120 && y == 2000 && w == 1158 && h == 832, "packing keeps a negative x and the rest");
    winios_ptr_map_unpack(winios_ptr_map_pack(0, 0, 65535, 1), &x, &y, &w, &h);
    EXPECT(w == 65535 && h == 1, "sizes are unsigned 16-bit");
    EXPECT(winios_ptr_map_pack(cx, cy, cw, ch) != 0, "a real rect never packs to 0 (0 means off)");
    if (!fails) printf("header-ok\n");
    return fails != 0;
}
'''
cc = shutil.which("cc") or shutil.which("clang")
if cc:
    with tempfile.TemporaryDirectory() as tmp:
        c = Path(tmp) / "t.c"
        c.write_text(harness)
        exe = Path(tmp) / "t"
        b = subprocess.run([cc, "-Wall", "-Werror", "-I", str(header.parent), "-o", str(exe), str(c)], capture_output=True, text=True)
        check("winios_ptr_map.h compiles on the host (-Wall -Werror)", b.returncode == 0, b.stderr)
        if b.returncode == 0:
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            check("the map is used only for a real window, moves the picture into it and back, and packs safely",
                  r.returncode == 0 and "header-ok" in r.stdout, r.stdout)
else:
    print("skip the host compile: no C compiler")


print("PASS: pointer map" if ok else "FAILED: pointer map")
sys.exit(0 if ok else 1)
