#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Godot 4's composition swap chain, for the game that asks (round 624, agent E2 S2b; Slay the Spire 2 BMVD7C and 20 more logs).

Godot 4.5's Direct3D 12 driver creates its swap chain with IDXGIFactory2::CreateSwapChainForComposition and then gives it to a
DirectComposition target of its window. dxgi-src.dll (the dxmt-dxgi-src variant, src/dxgi/dxgi_factory.cpp) serves the swap chain on
the game's window under env.MADEIRA_DXGI_COMPOSITION = 1 (unset: "Not implemented", E_NOTIMPL), and dcomp-optin.dll (the
wine-pe-dcomp-null variant, dlls/dcomp/device.c) is a device that accepts the composition calls and draws nothing
(env.MADEIRA_OPTIN_DLLS = dcomp).
"""
from pathlib import Path
import shutil, subprocess, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + str(detail)) if (detail and not cond) else ''))
    ok = ok and bool(cond)


def src(name):
    return Path(subprocess.run([str(root / 'tools/src.sh'), name], check=True, capture_output=True, text=True).stdout.strip())


dxgi_src = src('dxmt-dxgi-src')
SAY = '[dcomp] madeira-bcd null compositor'

# ---- DXGI: DXMT's factory ---------------------------------------------------------------------------------------------
fac = dxgi_src / 'src/dxgi/dxgi_factory.cpp'
check('dxgi-src.dll\'s factory is there', fac.exists(), fac)
out = fac.read_text() if fac.exists() else ''
HELPERS = ''
if out:
    h0 = out.index('/* madeira-bcd dxgi-composition-v1')
    HELPERS = out[h0:out.index('class MTLDXGIFactory', h0)]

HOST = r'''
#include <cstdio>
#include <cstring>
#include <cstdint>
typedef void *HWND; typedef int BOOL; typedef long LONG; typedef long long LONGLONG; typedef intptr_t LPARAM; typedef unsigned long DWORD;
#define TRUE 1
#define FALSE 0
#define CALLBACK
struct RECT { LONG left, top, right, bottom; };
typedef BOOL (CALLBACK *WNDENUMPROC)(HWND, LPARAM);
struct FakeWin { HWND h; int visible; LONG w, h2; };
static FakeWin g_wins[8]; static int g_n; static HWND g_fg; static DWORD g_fg_pid; static const char *g_env;
static BOOL IsWindowVisible(HWND h) { for (int i = 0; i < g_n; i++) if (g_wins[i].h == h) return g_wins[i].visible; return FALSE; }
static BOOL GetClientRect(HWND h, RECT *r) { for (int i = 0; i < g_n; i++) if (g_wins[i].h == h) { r->left = 0; r->top = 0; r->right = g_wins[i].w; r->bottom = g_wins[i].h2; return TRUE; } return FALSE; }
static BOOL EnumThreadWindows(DWORD, WNDENUMPROC f, LPARAM p) { for (int i = 0; i < g_n; i++) if (!f(g_wins[i].h, p)) break; return TRUE; }
static DWORD GetCurrentThreadId() { return 7; }
static HWND GetForegroundWindow() { return g_fg; }
static DWORD GetWindowThreadProcessId(HWND, DWORD *pid) { *pid = g_fg_pid; return 1; }
static DWORD GetCurrentProcessId() { return 42; }
static DWORD GetEnvironmentVariableA(const char *, char *v, DWORD n) { if (!g_env) return 0; strncpy(v, g_env, n); return (DWORD)strlen(g_env); }
@HELPERS@
static void reset() { g_n = 0; g_fg = nullptr; g_fg_pid = 0; }
int main(int argc, char **argv) {
  if (argc > 1) { g_env = argv[1][0] ? argv[1] : nullptr; printf("wanted %d\n", madeira_composition_wanted() ? 1 : 0); return 0; }
  reset(); g_wins[g_n++] = {(HWND)0x10, 1, 200, 100}; g_wins[g_n++] = {(HWND)0x20, 1, 1916, 1050}; g_wins[g_n++] = {(HWND)0x30, 0, 4000, 4000};
  printf("largest %p\n", madeira_composition_window());
  reset(); g_fg = (HWND)0x99; g_fg_pid = 42; printf("foreground-own %p\n", madeira_composition_window());
  reset(); g_fg = (HWND)0x99; g_fg_pid = 5; printf("foreground-other %p\n", madeira_composition_window());
  reset(); g_wins[g_n++] = {(HWND)0x40, 0, 800, 600}; printf("hidden-only %p\n", madeira_composition_window());
  return 0;
}
'''
cxx = shutil.which('c++')
if cxx and HELPERS:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / 'h.cpp').write_text(HOST.replace('@HELPERS@', HELPERS))
        b = subprocess.run([cxx, '-std=c++17', '-w', '-o', str(t / 'h'), str(t / 'h.cpp')], capture_output=True, text=True)
        check('the window choice and the switch compile on the host (fake Win32 calls)', b.returncode == 0, b.stderr[-1200:])
        if b.returncode == 0:
            res = dict(l.split(' ', 1) for l in subprocess.run([str(t / 'h')], capture_output=True, text=True).stdout.splitlines())
            check('the thread\'s visible window with the largest client area is chosen (a bigger hidden one is not)',
                  res.get('largest') in ('0x20',), res)
            check('...else the foreground window when this process owns it; not another process\'s; a hidden window alone is nothing',
                  res.get('foreground-own') == '0x99' and res.get('foreground-other') in ('0x0', '(nil)') and res.get('hidden-only') in ('0x0', '(nil)'), res)
            vals = {v: subprocess.run([str(t / 'h'), v], capture_output=True, text=True).stdout.strip() for v in ('1', '0', '', '11', 'yes')}
            check('only the exact value 1 turns it on', vals == {'1': 'wanted 1', '0': 'wanted 0', '': 'wanted 0', '11': 'wanted 0', 'yes': 'wanted 0'}, vals)

# ---- dcomp: the null compositor ---------------------------------------------------------------------------------------
shipped = root / 'app/Madeira/arm64ec-windows/dcomp-optin.dll'
if shipped.exists():
    check('the shipped dcomp-optin.dll is the null compositor (its marker)', SAY.encode() in shipped.read_bytes())

print('PASS: Godot composition' if ok else 'FAIL: Godot composition')
raise SystemExit(0 if ok else 1)
