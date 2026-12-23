#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""cmd.exe takes the aarch64-windows core (round 579); no Wine, no app build.

A library entry that is a .bat/.cmd starts "C:\\windows\\system32\\cmd.exe /c <file>" (Library.swift launchCommand).
WineProcessBridge.m picks the session core from the name: a backslash path means arm64ec-windows. cmd.exe is shipped only
as a native aarch64 program, so the session ran a native ARM64 cmd.exe against the ARM64EC kernel32 and stopped after
0.5 s with "could not load kernel32.dll, status c000007b" (VSWVB0, JFFRDP, H579EM, ZSRKW7: every log of such an entry).
The core is flipped to aarch64-windows for the target cmd.exe and for a native ARM64 program outside C:\\windows, and for
nothing else.

Part A cuts the name heuristic and the two override blocks out of the launch function. Part B compiles the production
predicates and these statements against the OLD decision over a grid of targets, MADEIRA_USE_ARM64EC values, i386 flags and
PE machines: the new answer differs from the old one only for those two kinds of target, from arm64ec to aarch64.
"""
from pathlib import Path
import re, subprocess, tempfile

root = Path(__file__).resolve().parents[2]
src = (root / "app/Madeira/WineProcessBridge.m").read_text().replace("\r\n", "\n")
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok = ok and bool(cond)


def function(source, start):
    a = source.index(start); b = source.index("{", a); depth = 1; c = b + 1
    while depth:
        depth += (source[c] == "{") - (source[c] == "}"); c += 1
    return source[a:c]


# ---- Part A: the launch function
thread = function(src, "static void *wine_process_thread(void *arg) {")
heuristic = re.search(r"BOOL use_arm64ec = \(force_ec[^;]*;", thread).group(0)
cmd_block = function(thread, "if (madeira_target_is_cmd(madeira_exe))")
# build 666 (issue #44): a native ARM64 program of the player's own (PE machine 0xaa64, outside C:\windows) takes aarch64 too
arm64_block = function(thread, "if (madeira_target_is_native_arm64(madeira_exe, target_machine))")

# ---- Part B: the production predicate and statements, against the old decision
pred = function(src, "static BOOL madeira_target_is_cmd(")
pred_arm64 = function(src, "static BOOL madeira_target_is_native_arm64(")
code = r"""
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>
#include <stdlib.h>
#include <stdint.h>
typedef int BOOL;
#define YES 1
#define NO 0
#define MADEIRA_IMAGE_FILE_MACHINE_ARM64 0xaa64
""" + pred + pred_arm64 + r"""

/* the OLD decision: the heuristic and the i386 override, as the launch function had them */
static int core_old(const char *madeira_exe, const char *force_ec, int i386)
{
    const BOOL is_i386_target = i386;
    """ + heuristic + r"""
    if (is_i386_target) use_arm64ec = NO;
    return use_arm64ec;
}

/* the NEW decision: the same statements, the production native ARM64 block (build 666) and the production cmd.exe block */
static int core_new(const char *madeira_exe, const char *force_ec, int i386, uint16_t target_machine)
{
    const BOOL is_i386_target = i386;
    """ + heuristic + r"""
    if (is_i386_target) use_arm64ec = NO;
    """ + arm64_block + r"""
    """ + cmd_block + r"""
    return use_arm64ec;
}

int main(void)
{
    const char *exes[] = {
        "cmd.exe", "CMD.EXE", "Cmd.Exe", "C:\\windows\\system32\\cmd.exe", "C:\\Windows\\System32\\CMD.EXE",
        "c:\\windows\\system32\\cmd.exe",
        "explorer.exe", "cube.exe", "cube-x64.exe", "hello-x64.exe", "services.exe", "notepad.exe",
        "C:\\windows\\syswow64\\cmd.exe", "C:\\Games\\cmd.exe", "C:\\Program Files\\Tool\\cmd.exe",
        "C:\\windows\\system32\\cmd.exe ", " cmd.exe", "cmd", "xcmd.exe", "cmd.exe.bat", "cmd.exe\\x", "D:\\windows\\system32\\cmd.exe",
        "C:\\windows\\system32\\notepad.exe", "C:\\windows\\system32\\explorer.exe", "C:\\Games\\NeoEE-BCD\\Play NeoEE.bat",
        "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Game\\game.exe", "C:\\Games\\x64\\cmd.exe", "C:\\Games\\game-x64.exe",
        "C:\\windows\\system32\\cmd-x64.exe", "", "a", "x64", "\\", "C:",
        "C:\\Games\\_forever_\\Wow-ARM64.exe", "C:\\windows\\system32\\start.exe", "C:\\WINDOWS\\system32\\wineboot.exe",
        "C:\\windowsgames\\arm.exe", "C:\\windows", "wineboot.exe",
    };
    const uint16_t machines[] = { 0, 0x8664, 0x14c, 0xaa64 };
    const char *forces[] = { NULL, "", "0", "1", "2", "true" };
    int flipped = 0, same = 0, arm64_flipped = 0;
    for (size_t e = 0; e < sizeof(exes) / sizeof(exes[0]); e++)
        for (size_t f = 0; f < sizeof(forces) / sizeof(forces[0]); f++)
            for (int i386 = 0; i386 < 2; i386++)
              for (size_t m = 0; m < sizeof(machines) / sizeof(machines[0]); m++)
            {
                int o = core_old(exes[e], forces[f], i386), n = core_new(exes[e], forces[f], i386, machines[m]);
                int cmd = madeira_target_is_cmd(exes[e]);
                int arm64 = machines[m] == 0xaa64 && strncasecmp(exes[e], "C:\\windows\\", 11) != 0;
                if (o != n)
                {
                    if (!((cmd || arm64) && o == YES && n == NO))
                    { printf("FAIL: exe=\"%s\" force=%s i386=%d machine=%#x old=%d new=%d\n", exes[e], forces[f] ? forces[f] : "(null)", i386, machines[m], o, n); return 1; }
                    flipped++;
                    if (!cmd) arm64_flipped++;
                }
                else same++;
                if (cmd && n != NO) { printf("FAIL: cmd.exe stayed arm64ec: \"%s\"\n", exes[e]); return 1; }
                if (arm64 && n != NO) { printf("FAIL: a native ARM64 program stayed arm64ec: \"%s\"\n", exes[e]); return 1; }
            }
    /* the four logged launches: old = arm64ec (the failure), new = aarch64 */
    if (core_old("C:\\windows\\system32\\cmd.exe", NULL, 0) != YES) { puts("FAIL: the old decision for the logged launch"); return 1; }
    if (core_new("C:\\windows\\system32\\cmd.exe", NULL, 0, 0xaa64) != NO) { puts("FAIL: the new decision for the logged launch"); return 1; }
    /* programs the library starts by themselves keep their cores */
    if (core_new("C:\\Program Files (x86)\\Steam\\steamapps\\common\\Game\\game.exe", NULL, 0, 0x8664) != YES) { puts("FAIL: a game path"); return 1; }
    if (core_new("C:\\Program Files (x86)\\Steam\\steamapps\\common\\Game\\game.exe", NULL, 0, 0) != YES) { puts("FAIL: an unprobed game path"); return 1; }
    if (core_new("explorer.exe", NULL, 0, 0) != NO) { puts("FAIL: explorer.exe"); return 1; }
    if (core_new("cube-x64.exe", NULL, 0, 0) != YES) { puts("FAIL: a test x64 program"); return 1; }
    if (core_new("C:\\Games\\cmd.exe", NULL, 0, 0x8664) != YES) { puts("FAIL: a user's own cmd.exe elsewhere"); return 1; }
    /* build 666 (issue #44): WoW Forever's ARM64 client takes aarch64; Wine's own programs in C:\windows keep their answer */
    if (core_new("C:\\Games\\_forever_\\Wow-ARM64.exe", NULL, 0, 0xaa64) != NO) { puts("FAIL: the native ARM64 game"); return 1; }
    if (core_new("C:\\windows\\system32\\start.exe", NULL, 0, 0xaa64) != YES) { puts("FAIL: a system32 program read through a stale link"); return 1; }
    if (flipped == 0 || same == 0 || arm64_flipped == 0) { puts("FAIL: the grid did not cover both outcomes"); return 1; }
    printf("grid ok: %d inputs differ (cmd.exe, and %d native ARM64 programs outside C:\\windows; arm64ec -> aarch64), %d are identical\n",
           flipped, arm64_flipped, same);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    c = Path(tmp) / "check.c"; exe = Path(tmp) / "check"; c.write_text(code)
    subprocess.run(["cc", "-std=gnu11", "-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                    "-Werror=implicit-function-declaration", str(c), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True)
    check("production predicate and statements: only cmd.exe and native ARM64 programs change, only arm64ec -> aarch64 (%s)" % out.stdout.strip().replace("\n", " | "),
          out.returncode == 0 and "grid ok" in out.stdout)

import sys
sys.exit(0 if ok else 1)
