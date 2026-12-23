#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_STEAM_IDENTITY = none: a session without any Steam game identity (lead, 2026-10-24).

Outside a Dock session WineProcessBridge.m publishes one fixed Steam identity (SteamAppId 356400) to every program.
Rockstar's launcher of the Epic GTA V / RDR2 took itself for the Steam version and stopped with
LAUNCHER_ERR_STEAM_FAILED (113). The switch removes the three variables for that game only.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
failed = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        failed.append(name)


bridge = (root / 'app/Madeira/WineProcessBridge.m').read_text()
start = bridge.index('        const char *dock_session = getenv("MADEIRA_DOCK_SESSION");')
end = bridge.index('        unsetenv("MADEIRA_STEAM_APPPATH");', start) + len('        unsetenv("MADEIRA_STEAM_APPPATH");')
block = bridge[start:end]

harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#define dprintf(fd, ...) printf(__VA_ARGS__)
static void show(void) {
    const char *names[] = {"SteamAppPath", "SteamGameId", "SteamAppId"};
    for (int i = 0; i < 3; i++) { const char *v = getenv(names[i]); printf("%s=%s\n", names[i], v ? v : "(unset)"); }
}
int main(void) {
    setenv("SteamAppId", "999", 1);   /* something earlier: the switch must remove it too */
BLOCK
    show();
    return 0;
}
'''.replace('BLOCK', block)
cases = {
    'unset': {},
    'other value': {'MADEIRA_STEAM_IDENTITY': '0'},
    'none': {'MADEIRA_STEAM_IDENTITY': 'none'},
    'Dock': {'MADEIRA_DOCK_SESSION': '1'},
    'Dock + none': {'MADEIRA_DOCK_SESSION': '1', 'MADEIRA_STEAM_IDENTITY': 'none'},
    'direct start': {'MADEIRA_STEAM_APPID': '271590', 'MADEIRA_STEAM_APPPATH': 'C:\\Games\\GTAV'},
    'direct start + none': {'MADEIRA_STEAM_APPID': '271590', 'MADEIRA_STEAM_APPPATH': 'C:\\Games\\GTAV', 'MADEIRA_STEAM_IDENTITY': 'none'},
}
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'h.c'
    src.write_text(harness)
    exe = Path(tmp) / 'h'
    b = subprocess.run(['cc', '-w', '-o', str(exe), str(src)], capture_output=True, text=True)
    check('the bridge block compiles in the harness', b.returncode == 0)
    if b.returncode:
        print(b.stderr[-1500:])
    else:
        out = {}
        for name, env in cases.items():
            e = {k: v for k, v in os.environ.items() if not k.startswith(('MADEIRA_', 'Steam'))}
            e.update(env)
            out[name] = subprocess.run([str(exe)], capture_output=True, text=True, env=e).stdout
        fixed = 'SteamAppPath=C:\\Program Files\\Thumper\nSteamGameId=356400\nSteamAppId=356400\n'
        none = 'SteamAppPath=(unset)\nSteamGameId=(unset)\nSteamAppId=(unset)\n'
        check('unset: the fixed identity, as before', out['unset'].endswith(fixed))
        check('any other value: the fixed identity, as before', out['other value'].endswith(fixed))
        check('none: no identity at all (even one set earlier)', out['none'].endswith(none))
        check('Dock: none, as before', out['Dock'].endswith(none))
        check('Dock with the switch: still none', out['Dock + none'].endswith(none))
        check("a direct Steam start: the game's own identity, as before",
              out['direct start'].endswith('SteamAppPath=C:\\Games\\GTAV\nSteamGameId=271590\nSteamAppId=271590\n'))
        check('a direct Steam start with the switch: none', out['direct start + none'].endswith(none))


if failed:
    print(f'FAILED: steam identity ({len(failed)})')
    sys.exit(1)
print('PASS: steam identity')
