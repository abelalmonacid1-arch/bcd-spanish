#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""dxcompiler-optin.dll (env.MADEIRA_OPTIN_DLLS = dxcompiler): the DirectX Shader Compiler for wgpu games (round 663, item 7c).

skate. 2 PC port (wgpu 30, Direct3D 12 back end; Send Log JQ0202, build 653) stopped at its first pipeline: wgpu found no
dxcompiler.dll, compiled with FXC (Wine's d3dcompiler_47.dll, vkd3d-shader), and naga declares a Shader Model 5.1 resource array in
every shader with a texture (`SamplerState nagaSamplerHeap[2048]`), which vkd3d-shader does not implement (E5017; upstream vkd3d
master of 2026-11-12 neither). madeira-d3d12's DXBC backend would also refuse such a range (madeira_ir_unix.mm: only singletons, only
space 0). With a dxcompiler.dll on the search path wgpu 30 (Dx12Compiler::Auto) compiles to DXIL, which madeira-d3d12 converts with
Apple's Metal Shader Converter. BCD builds DXC from source for ARM64EC Windows; nothing of it changes a game that does not list it:

  - tools/build-dxcompiler.sh: the host tablegen tools, the ARM64EC DLL (no SPIR-V, no tests, no DXBC converter, the C++ runtime
    linked in, no build machine path), stripped, checked (tools/check-dxcompiler-shipped.py) and shipped as
    arm64ec-windows/dxcompiler-optin.dll; the make step mk/steps/7870-dxcompiler.sh runs it with the pin as an input and only warns
    when it fails.

A built DLL (BCD_DXC_DLL, or build/obj/dxc/dxcompiler.dll) and the shipped one are held to tools/check-dxcompiler-shipped.py.
With a host Wine and an x86-64 DXC at hand (BCD_HOST_WINE = a wine binary that runs x86-64 programs, plus BCD_DXC_DLL), it also builds tests/host/dxc/dxc-probe.exe and fxc-probe.exe with llvm-mingw and runs them: FXC must stop with
E5017 on naga 30.0.1's HLSL (tests/host/dxc/naga-textured-wgpu.hlsl: naga-cli 30.0.1's output for textured.wgsl, its comparison heap
moved to register(s2048, space0) as wgpu-hal's dx12/device.rs binds it), and DXC must compile both of its stages to hashed DXIL; with
BCD_NATIVE_DXC (a dxc for the Mac built from the same tag) the DXIL must disassemble exactly as what the native compiler writes
(shader hash and ident string aside). No Wine runs otherwise.
"""
from pathlib import Path
import importlib.util
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what)
    ok = ok and bool(cond)


# ---------------------------------------------------------------- a built DLL, when there is one
dll = Path(os.environ.get('BCD_DXC_DLL') or (root / 'build/obj/dxc/dxcompiler.dll'))
shipped = root / 'app/Madeira/arm64ec-windows/dxcompiler-optin.dll'
spec2 = importlib.util.spec_from_file_location('check_dxcompiler_shipped', root / 'tools/check-dxcompiler-shipped.py')
cds = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(cds)
for f in (dll, shipped):
    if f.exists():
        bad = cds.problems(f)
        check('%s: x86-64, DxcCreateInstance(2), only Wine\'s system DLLs and the UCRT imported, DXC 1.9 (%s)' % (f.name, bad or 'clean'), not bad)
    else:
        print('skip %s (not built here)' % f)
if dll.exists() and shipped.exists():
    check('the shipped dxcompiler-optin.dll is the built DLL', dll.read_bytes() == shipped.read_bytes())

# ---------------------------------------------------------------- the host run (optional)
wine = os.environ.get('BCD_HOST_WINE')
mingw = Path(os.environ.get('MINGW') or (root / 'toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin'))
if wine and os.environ.get('BCD_DXC_DLL') and dll.exists() and (mingw / 'x86_64-w64-mingw32-clang').exists():
    probe = root / 'tests/host/dxc'
    work = Path(tempfile.mkdtemp(prefix='check-dxc-'))
    env = dict(os.environ, WINEDEBUG='-all', WINEDLLOVERRIDES='mscoree,mshtml=')
    env.setdefault('WINEPREFIX', str(work / 'prefix'))
    for exe in ('dxc-probe', 'fxc-probe'):
        subprocess.run([str(mingw / 'x86_64-w64-mingw32-clang'), '-O1', '-o', str(work / (exe + '.exe')), str(probe / (exe + '.c'))], check=True)
    (work / 'dxcompiler.dll').write_bytes(dll.read_bytes())
    for name in ('naga-textured-wgpu.hlsl', 'sm51-array-test.hlsl'):
        (work / name).write_bytes((probe / name).read_bytes())

    def run(*args):
        r = subprocess.run([wine] + list(args), cwd=work, env=env, capture_output=True, text=True, errors='replace', timeout=600)
        return r.returncode, (r.stdout + r.stderr).replace('\r', '')

    rc, out = run('fxc-probe.exe', 'naga-textured-wgpu.hlsl', 'fs_main', 'ps_5_1')
    check("host Wine: FXC stops on naga's sampler heap exactly as in JQ0202 (12:14 E5017, 13:52 E5000/E5008)",
          rc != 0 and ':12:14: E5017: Aborting due to not yet implemented feature: Shader model 5.1+ resource array.' in out
          and ':13:52: E5008: Array size is not a positive integer constant.' in out)
    (work / 'invalid.hlsl').write_text('float4 main(float4 p:SV_Position):SV_Target { return bcd_unknown(p); }\n')
    rc, out = run('dxc-probe.exe', 'dxcompiler.dll', 'invalid.hlsl', 'main', 'ps_6_6', 'invalid.dxil')
    check('DXC reports an invalid shader without writing a provisional or empty object',
          rc == 8 and 'error:' in out and 'bcd_unknown' in out and not (work / 'invalid.dxil').exists())
    native = os.environ.get('BCD_NATIVE_DXC')
    for name, ep, target in (('naga-textured-wgpu.hlsl', 'fs_main', 'ps_6_6'), ('naga-textured-wgpu.hlsl', 'vs_main', 'vs_6_6'),
                             ('sm51-array-test.hlsl', 'main', 'ps_6_6')):
        outname = '%s-%s.dxil' % (name.split('.')[0], ep)
        rc, out = run('dxc-probe.exe', 'dxcompiler.dll', name, ep, target, outname)
        check('host Wine: DXC 1.9 (BCD\'s DLL, called as wgpu calls it) compiles %s %s %s to hashed DXIL' % (name, ep, target),
              rc == 0 and 'IDxcVersionInfo::GetVersion hr=0 -> 1.9' in out and 'status=0 ' in out and 'magic DXBC, digest set (hashed)' in out)
        if native and Path(native).exists():
            ref = work / ('ref-' + outname)
            subprocess.run([native, '-E', ep, '-T', target, '-HV', '2018', '-no-warnings', '-Ges', '-Fo', str(ref), name], cwd=work, check=True,
                           capture_output=True)

            def listing(obj):
                # the native compiler's disassembly without the two lines that differ by construction: the shader hash (it covers the
                # ident string) and the ident "dxc(private) 1.9.0.1 (...)", which names the commit the DLL was built from
                text = subprocess.run([native, '-dumpbin', str(obj)], cwd=work, capture_output=True, text=True).stdout
                return [l for l in text.splitlines() if not l.startswith('; shader hash:') and 'dxc(private)' not in l]
            a, b = listing(work / outname), listing(ref)
            check('  ... the same DXIL as DXC 1.9.2609 for the Mac writes (disassembly, shader hash and ident string aside)', a and a == b)
else:
    print('skip the host run (BCD_HOST_WINE names no wine, or BCD_DXC_DLL no x86-64 DXC, or no llvm-mingw here)')

print('PASS: dxcompiler opt-in' if ok else 'FAILED: dxcompiler opt-in')
sys.exit(0 if ok else 1)
