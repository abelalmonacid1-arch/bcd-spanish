#!/usr/bin/env python3
"""Opt-in feature level 12_1 and shader model 6.7 of the D3D12 runtime
(bcd.cfg d3d12-fl-12-1 and d3d12-sm-6-7).

madeira-d3d12/src/pe/madeira_d3d12.c, mad_fl_ceiling(): 12_0 is the highest
feature level the runtime claims unless the game's file (or bcd.cfg) sets
d3d12-fl-12-1 = 1, which raises it to 12_1. Microsoft Flight Simulator 2024
creates its device at 12_1 and stops at "Impossible to create DirectX12
device, Error 0x80004001" when that is refused (build 538). It also requires
shader model 6.7: mad_sm_ceiling() caps SHADER_MODEL at 6.6 unless
d3d12-sm-6-7 = 1 raises it to 6.7.
"""
import pathlib, shutil, subprocess, sys, tempfile

R = pathlib.Path(__file__).resolve().parents[2]
SRC = (R / "madeira-d3d12/src/pe/madeira_d3d12.c").read_text()
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok = ok and bool(cond)


def body(start):
    i = SRC.index(start)
    return SRC[i:SRC.index("\n}\n", i) + 3]


fl = body("static D3D_FEATURE_LEVEL mad_fl_ceiling(void) {")
probe = body("HRESULT WINAPI D3D12CreateDevice(IUnknown *adapter, D3D_FEATURE_LEVEL min_level,")
sm = body("static D3D_SHADER_MODEL mad_sm_ceiling(void) {")

cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
check("a C compiler is available", cc)
if cc:
    harness = r'''
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
typedef long HRESULT; typedef void IUnknown; typedef const void *REFIID;
#define WINAPI
#define S_FALSE 1
#define E_INVALIDARG ((HRESULT)0x80070057)
#define E_NOTIMPL ((HRESULT)0x80004001)
typedef enum { D3D_FEATURE_LEVEL_11_0 = 0xb000, D3D_FEATURE_LEVEL_12_0 = 0xc000,
               D3D_FEATURE_LEVEL_12_1 = 0xc100, D3D_FEATURE_LEVEL_12_2 = 0xc200 } D3D_FEATURE_LEVEL;
typedef enum { D3D_SHADER_MODEL_6_0 = 0x60, D3D_SHADER_MODEL_6_6 = 0x66 } D3D_SHADER_MODEL;
static long long cfg_on;
static long long mad_cfg_int_pe(const char *key, long long dflt) {
    return (strcmp(key, "d3d12-fl-12-1") && strcmp(key, "d3d12-sm-6-7")) ? dflt : cfg_on;
}
static void d3d12_log(const char *fmt, ...) { (void)fmt; }
static void mad_pin_graphics_dlls(void) {}
static void mad_preload_dlls(void) {}
static HRESULT MadeiraD3D12CreateDevice(IUnknown *a, D3D_FEATURE_LEVEL l, REFIID r, void **d) {
    (void)a; (void)l; (void)r; (void)d; return 0;
}
''' + fl + "\n" + sm + "\n" + probe + r'''
int main(int argc, char **argv) {
    (void)argv;
    cfg_on = argc > 1;
    printf("%x %ld %ld %ld %ld %x\n", (unsigned)mad_fl_ceiling(),
           D3D12CreateDevice(0, D3D_FEATURE_LEVEL_11_0, 0, 0), D3D12CreateDevice(0, D3D_FEATURE_LEVEL_12_0, 0, 0),
           D3D12CreateDevice(0, D3D_FEATURE_LEVEL_12_1, 0, 0), D3D12CreateDevice(0, D3D_FEATURE_LEVEL_12_2, 0, 0),
           (unsigned)mad_sm_ceiling());
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        c = pathlib.Path(td) / "fl.c"
        exe = pathlib.Path(td) / "fl"
        c.write_text(harness)
        built = subprocess.run([cc, "-std=c11", "-Wall", "-Werror", "-Wno-unused-function", "-o", str(exe), str(c)],
                               capture_output=True, text=True)
        check("the ceiling and the probe compile on the host", built.returncode == 0)
        if built.returncode != 0:
            print(built.stderr)
        else:
            off = subprocess.run([str(exe)], capture_output=True, text=True).stdout.split()
            on = subprocess.run([str(exe), "on"], capture_output=True, text=True).stdout.split()
            inval = str(0x80070057)
            check("keys off: ceiling 12_0; the probe accepts 11_0 and 12_0, refuses 12_1 and 12_2; shader model 6.6",
                  off == ["c000", "1", "1", inval, inval, "66"])
            check("keys on: ceiling 12_1; the probe accepts up to 12_1, still refuses 12_2; shader model 6.7",
                  on == ["c100", "1", "1", "1", inval, "67"])

print("PASS: d3d12-fl-12-1, d3d12-sm-6-7" if ok else "FAIL: d3d12-fl-12-1, d3d12-sm-6-7")
sys.exit(0 if ok else 1)
