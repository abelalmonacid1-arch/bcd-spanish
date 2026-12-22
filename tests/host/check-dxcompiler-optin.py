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

  - the source: the pinned worktree build/src/dxc-arm64ec (build/pins.txt, tools/src.sh; the bcd-dxc fork), DXC v1.9.2609 with BCD's
    two commits: Raed Rizqie's MinGW-w64 port (DXC pull request #8265) without its StringRef.h hunk that removes the
    is_nothrow_constructible specialisations and without its MS_SUPPORT_VARIABLE_LANGOPTS define (with it the compiler read HLSL as C:
    "unknown type name 'float4'", found on the host), and LLVM's generic host query on ARM64EC;
  - tools/build-dxcompiler.sh: the host tablegen tools, the ARM64EC DLL (no SPIR-V, no tests, no DXBC converter, the C++ runtime
    linked in, no build machine path), stripped, checked (tools/check-dxcompiler-shipped.py) and shipped as
    arm64ec-windows/dxcompiler-optin.dll; the make step mk/steps/7870-dxcompiler.sh runs it with the pin as an input and only warns
    when it fails;
  - RecommendationsPolicy lets a list name dxcompiler; the catalog note says what it is; auto-tune's wgpu-fxc-sm51-dxcompiler adds it
    after FXC's E5017 and comes before the noFix d3dcompile-sm51-resource-array; the skate. 2 row has it from build 663;
  - licences and notices: NCSA, kept as received; Microsoft's release binaries are not used.

A built DLL (BCD_DXC_DLL, or build/obj/dxc/dxcompiler.dll) and the shipped one are held to tools/check-dxcompiler-shipped.py.
With a host Wine and an x86-64 DXC at hand (BCD_HOST_WINE = a wine binary that runs x86-64 programs, plus BCD_DXC_DLL), it also builds tests/host/dxc/dxc-probe.exe and fxc-probe.exe with llvm-mingw and runs them: FXC must stop with
E5017 on naga 30.0.1's HLSL (tests/host/dxc/naga-textured-wgpu.hlsl: naga-cli 30.0.1's output for textured.wgsl, its comparison heap
moved to register(s2048, space0) as wgpu-hal's dx12/device.rs binds it), and DXC must compile both of its stages to hashed DXIL; with
BCD_NATIVE_DXC (a dxc for the Mac built from the same tag) the DXIL must disassemble exactly as what the native compiler writes
(shader hash and ident string aside). No Wine runs otherwise.
"""
from pathlib import Path
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what)
    ok = ok and bool(cond)


# ---------------------------------------------------------------- the source and the build script
build = (root / 'tools/build-dxcompiler.sh').read_text()
toolchain = (root / 'build/dxc-win/mingw-arm64ec.cmake').read_text()
source = (root / 'build/dxc-win/BCD-SOURCE.txt').read_text()
pins = {l.split()[0]: l.split()[1:] for l in (root / 'build/pins.txt').read_text().splitlines() if l.strip() and not l.startswith('#')}
check('build/pins.txt pins dxc-arm64ec to a commit of the bcd-dxc fork',
      pins.get('dxc-arm64ec', [''])[0] == 'https://github.com/ssig33/bcd-dxc' and re.fullmatch(r'[0-9a-f]{40}', pins['dxc-arm64ec'][1]))
dxc = root / 'build/src/dxc-arm64ec'
if not (dxc / 'include/dxc/dxcapi.h').exists():
    subprocess.run(['bash', str(root / 'tools/src.sh'), 'dxc-arm64ec'], capture_output=True, text=True)
check('the pinned worktree build/src/dxc-arm64ec is there, at the pinned commit',
      (dxc / 'include/dxc/dxcapi.h').exists()
      and subprocess.run(['git', '-C', str(dxc), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip() == pins['dxc-arm64ec'][1])
if (dxc / 'include/dxc/dxcapi.h').exists():
    msgs = subprocess.run(['git', '-C', str(dxc), 'log', '-2', '--format=%B%x00'], capture_output=True, text=True).stdout.split('\0')
    check("its two BCD commits: the MinGW-w64 build (Raed Rizqie's DXC pull request #8265, on v1.9.2609 at 01b62ad4) and the generic host query",
          len(msgs) >= 2 and 'generic host query' in msgs[0] and 'pull request #8265' in msgs[1] and 'Raed Rizqie' in msgs[1]
          and '01b62ad47db7dee3dd33f90e7339cf9e860b3f93' in msgs[1] and 'c1d55772d52b54a28c69f713964295d7a407da7f' in msgs[1])
    winadapter = (dxc / 'include/dxc/WinAdapter.h').read_text()
    check('MS_SUPPORT_VARIABLE_LANGOPTS is not defined (HLSL language options stay fixed) and MinGW has the out-of-class definitions',
          'MS_SUPPORT_VARIABLE_LANGOPTS' not in (dxc / 'tools/clang/CMakeLists.txt').read_text()
          and '#if defined(LLVM_ON_UNIX) || defined(__MINGW32__)' in (dxc / 'tools/clang/lib/Basic/LangOptions.cpp').read_text())
    check("MinGW-w64's own COM headers for the Windows build (the vtables a Windows program calls)",
          '#include <unknwn.h>' in winadapter and '#include <objidl.h>' in winadapter and '#ifndef _MSC_VER' in winadapter)
    stringref = (dxc / 'include/llvm/ADT/StringRef.h').read_text()
    check("StringRef.h keeps its is_nothrow_constructible specialisations (v1.9.2609 skips them under libc++) and gains <cstdint>",
          'struct is_nothrow_constructible <std::string, llvm::StringRef>' in stringref and '#include <cstdint>' in stringref)
    check('ARM64EC takes LLVM\'s generic host query (no x86 CPUID on the host core)',
          '#if !defined(__arm64ec__) && (defined(i386)' in (dxc / 'lib/Support/Host.cpp').read_text())
check('the script builds the pinned worktree',
      'SRC="$("$ROOT/tools/src.sh" dxc-arm64ec)"' in build and 'git -C "$SRC" apply' not in build)
check('the Windows build: the ARM64EC llvm-mingw toolchain file, the host tablegen tools, SPIR-V, tests and the DXBC converter off, the runtime linked in',
      '-DCMAKE_TOOLCHAIN_FILE="$ROOT/build/dxc-win/mingw-arm64ec.cmake"' in build and '-DLLVM_TABLEGEN="$WORK/host/bin/llvm-tblgen"' in build
      and '-DCLANG_TABLEGEN="$WORK/host/bin/clang-tblgen"' in build and '-DENABLE_SPIRV_CODEGEN=OFF' in build
      and '-DHLSL_INCLUDE_TESTS=OFF' in build and '-DHLSL_BUILD_DXILCONV=OFF' in build
      and '-DCMAKE_SHARED_LINKER_FLAGS="-static -Wl,--gc-sections,--no-insert-timestamp"' in build
      and 'ninja -C "$WORK/ec" -j"$JOBS" dxcompiler' in build)
check('the toolchain file is arm64ec-w64-mingw32 from MINGW_BIN',
      'set(CMAKE_SYSTEM_NAME Windows)' in toolchain and 'set(CMAKE_SYSTEM_PROCESSOR arm64ec)' in toolchain
      and '"${MINGW_BIN}/arm64ec-w64-mingw32-clang++"' in toolchain)
check('the compiler\'s __FILE__ paths are mapped away (-ffile-prefix-map for WORK, SRC and the toolchain), so the DLL names no build machine path',
      'FLAGS="-ffile-prefix-map=$WORK=build -ffile-prefix-map=$SRC=dxc -ffile-prefix-map=$(dirname "$MINGW")=toolchain"' in build
      and '-DCMAKE_CXX_FLAGS="$FLAGS"' in build and '-DCMAKE_C_FLAGS="$FLAGS"' in build)
check('the result is stripped, checked (tools/check-dxcompiler-shipped.py, ARM64EC code with x64 entry thunks), and shipped as '
      'dxcompiler-optin.dll (never as dxcompiler.dll)',
      '"$MINGW/arm64ec-w64-mingw32-strip" -o "$WORK/dxcompiler.dll"' in build and "tools/check-dxcompiler-shipped.py" in build
      and "arch['kind'] == 'ARM64EC+x64'" in build and '"$SHIP_DIR/dxcompiler-optin.dll"' in build
      and not re.search(r'SHIP_DIR/dxcompiler\.dll', build))
check('BCD-SOURCE.txt names the version, the commit, the fork, the licence, the PR and that Microsoft\'s binaries are not used',
      'DXC 1.9.2609' in source and '01b62ad47db7dee3dd33f90e7339cf9e860b3f93' in source and 'NCSA' in source
      and 'https://github.com/ssig33/bcd-dxc' in source and 'pull request #8265 by Raed Rizqie' in source
      and 'NOT used: Microsoft\'s own release binaries' in source)

# ---------------------------------------------------------------- licences and notices
lic = root / 'LICENSES/DirectXShaderCompiler-LICENSE.txt'
tpn = root / 'LICENSES/DirectXShaderCompiler-ThirdPartyNotices.txt'
check("DXC's LICENSE.TXT and ThirdPartyNotices.txt are kept, and the app carries the same bytes",
      lic.exists() and tpn.exists() and b'University of Illinois/NCSA' in lic.read_bytes()
      and (root / 'app/Madeira/legal/LICENSES/DirectXShaderCompiler-LICENSE.txt').read_bytes() == lic.read_bytes()
      and (root / 'app/Madeira/legal/LICENSES/DirectXShaderCompiler-ThirdPartyNotices.txt').read_bytes() == tpn.read_bytes())
notices = (root / 'THIRD-PARTY-NOTICES.md').read_text()
short = (root / 'app/Madeira/licenses/THIRD-PARTY-NOTICES.txt').read_text()
check('THIRD-PARTY-NOTICES.md has DXC\'s row (licence, the patch and its author, the DLL, not Microsoft\'s binaries)',
      '| **DirectX Shader Compiler (DXC)** 1.9.2609' in notices and 'Raed Rizqie' in notices
      and '`arm64ec-windows/dxcompiler-optin.dll`' in notices and 'LICENSES/DirectXShaderCompiler-LICENSE.txt' in notices)
check('the shipped short notice names it', 'DirectX Shader Compiler 1.9.2609' in short and 'dxcompiler-optin.dll' in short)
gitignore = (root / '.gitignore').read_text()
check('the DLL is not committed', 'app/Madeira/arm64ec-windows/dxcompiler-optin.dll\n' in gitignore)

# ---------------------------------------------------------------- the make step
wf = (root / 'build/obj/build-definition.txt').read_text()
step = (root / 'mk/steps/7870-dxcompiler.sh').read_text()
check('make: mk/steps/7870-dxcompiler.sh runs the script with the pin, the script, the toolchain file and the DLL check as inputs, '
      'dxcompiler-optin.dll as its output, and only warns when it fails',
      'bash tools/build-dxcompiler.sh' in step
      and '# inputs: pin:dxc-arm64ec tools/build-dxcompiler.sh build/dxc-win/mingw-arm64ec.cmake tools/check-dxcompiler-shipped.py' in step
      and '# outputs: app/Madeira/arm64ec-windows/dxcompiler-optin.dll' in step and '# failure: warn' in step)
check('mk/checks.txt runs this check', 'python3 tests/host/check-dxcompiler-optin.py' in wf)

# ---------------------------------------------------------------- the app: policy, bridge, catalog
policy = (root / 'app/Madeira/GameRecommendationsList.swift').read_text()
case = policy[policy.index('case "MADEIRA_OPTIN_DLLS":'):policy.index('case "MADEIRA_WG_VPROC":')]
allowlist, refusal = case.split('}) else {', 1)
check('a downloaded list may name dxcompiler', '|| $0 == "dxcompiler"' in allowlist and 'combase, or dxcompiler,' in refusal)
bridge = (root / 'app/Madeira/WineProcessBridge.m').read_text()
blk = bridge[bridge.index('const char *optList = getenv("MADEIRA_OPTIN_DLLS");'):]
check('the bridge links any shipped <name>-optin.dll the game lists as <name>.dll in sysx64 (where an x64 program finds it) and '
      'removes only a link of ours otherwise (no code of its own for dxcompiler)',
      'hasSuffix:@"-optin.dll"' in blk and 'drive_c/windows/sysx64' in blk and '[to.lastPathComponent isEqualToString:file]' in blk
      and 'dxcompiler' not in bridge)
gen = (root / 'build/tools/gen-config-catalog.py').read_text()
opt = gen[gen.index('"env.MADEIRA_OPTIN_DLLS": {'):gen.index('"env.MADEIRA_WINTYPES": {')]
check('the catalog says what dxcompiler is and that auto-tune adds it', 'dxcompiler is not one of Wine\'s' in opt
      and '"tools/build-dxcompiler.sh"' in opt and 'combase, dxcompiler, mscms and (with' in opt)

# ---------------------------------------------------------------- auto-tune: the rule and its fixture
spec = importlib.util.spec_from_file_location('autotune_rules', root / 'build/tools/autotune_rules.py')
atr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(atr)
rules = {r['id']: r for r in atr.RULES}
new = rules.get('wgpu-fxc-sm51-dxcompiler', {})
old = rules.get('d3dcompile-sm51-resource-array', {})
check('wgpu-fxc-sm51-dxcompiler adds env.MADEIRA_OPTIN_DLLS = dxcompiler at once after FXC\'s E5017, and not again once linked',
      new.get('lines') == ['env.MADEIRA_OPTIN_DLLS = dxcompiler'] and new.get('noRetry') is True
      and new.get('all') == [{'has': ['FXC D3DCompile error', 'Shader model 5.1+ resource array']}]
      and new.get('none') == [{'has': ['MADEIRA_OPTIN_DLLS: dxcompiler.dll -> dxcompiler-optin.dll']}])
check('it comes before the noFix d3dcompile-sm51-resource-array, which stays for what is left',
      old.get('noFix') is True and old.get('lines') == [] and new.get('priority', 99) < old.get('priority', 0))
check('only this rule names dxcompiler', [r['id'] for r in atr.RULES if 'dxcompiler' in json.dumps(r.get('lines', []))]
      == ['wgpu-fxc-sm51-dxcompiler'])
generated = (root / 'app/Madeira/AutoTuneRules.generated.swift').read_text()
check('the generated rule table has it', '"wgpu-fxc-sm51-dxcompiler"' in generated and '"env.MADEIRA_OPTIN_DLLS = dxcompiler"' in generated)
fx = root / 'tests/fixtures/autotune'
exp = json.loads((fx / 'skate2-sm51-resource-array-2026-11-11.expect').read_text())
fxlog = (fx / 'skate2-sm51-resource-array-2026-11-11.log').read_text()
check('the fixture from Send Log JQ0202 gets the line first (wgpu-fxc-sm51-dxcompiler, then the noFix rule)',
      exp['next'] == ['env.MADEIRA_OPTIN_DLLS = dxcompiler'] and exp['matched'][:2] == ['wgpu-fxc-sm51-dxcompiler', 'd3dcompile-sm51-resource-array']
      and 'FXC D3DCompile error' in fxlog and 'E5017: Aborting due to not yet implemented feature: Shader model 5.1+ resource array.' in fxlog
      and '[build] v0.1.653 (653)' in fxlog)

# ---------------------------------------------------------------- the list
recs = json.loads((root / 'recommended/recommendations.json').read_text())
row = next((r for r in recs['rules'] if r['id'] == 'skate2-pc'), {})
lines = [c if isinstance(c, str) else c['line'] for c in row.get('config', [])]
check('skate. 2 PC port\'s row has the line from build 663 (the first build with the DLL)',
      row.get('minBuild') == 663 and 'env.MADEIRA_OPTIN_DLLS = dxcompiler' in lines and row.get('match') == {'programs': [{'name': 'skate2-pc.exe'}]})
named = [r['id'] for r in recs['rules'] if 'dxcompiler' in json.dumps(r.get('config', []) + r.get('smallRAMConfig', []))]
check('no other list names dxcompiler (every other game is as before)', named == ['skate2-pc'])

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
