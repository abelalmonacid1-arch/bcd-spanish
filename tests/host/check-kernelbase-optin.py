#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""kernelbase-optin.dll: the Wine fork's kernelbase with the zero-mitigation diagnostic, for the game that lists it (Glyphica).

Glyphica: Typing Survival failed with ChakraCore's fail-fast with env.MADEIRA_ZERO_MITIGATION_POLICY = 1 set (7611AG, build 600;
J9JDBG, build 623). The shipped arm64ec-windows/kernelbase.dll is built from the Wine fork and reads the key; kernelbase-optin.dll is
built from the variant worktree build/src/wine-pe-zero-mitigation-diag (build/pins.txt, build/wine12/profiles.py), which also logs
what GetProcessMitigationPolicy did and exports SetProcessValidCallTargets (ChakraCore looks it up). The game's list gives it with
env.MADEIRA_OPTIN_DLLS = kernelbase.

Checks: the shipped kernelbase.dll and kernelbase-optin.dll (both read the key; only the opt-in one has the diagnostic and
SetProcessValidCallTargets); tools/verify-kernelbase-optin.py (accepts the built kernelbase-optin.dll; refuses a kernelbase without
the key; accepts the same exports with the key's UTF-16 name; refuses another machine); the build (profiles.py builds the variant
from its pinned worktree, the Wine 12 PE step names the pin); the bridge's opt-in loop links it for the session and skips no
kernelbase; the Wine 12 PE profiles are built and staged before verification; the variant's process.c has the switch inside
GetProcessMitigationPolicy and SetProcessValidCallTargets (WINE_SRC); the list and the auto-tune rule give the DLL together with the key.
"""
from pathlib import Path
import json, os, shutil, struct, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + str(detail)) if (detail and not cond) else ''))
    ok = ok and bool(cond)


shipped = root / 'app/Madeira/arm64ec-windows/kernelbase.dll'
optin = root / 'app/Madeira/arm64ec-windows/kernelbase-optin.dll'
tool = root / 'tools/verify-kernelbase-optin.py'
MARK = 'MADEIRA_ZERO_MITIGATION_POLICY'
if shipped.exists() and optin.exists():
    data = shipped.read_bytes()
    odata = optin.read_bytes()
    key = MARK.encode('utf-16-le')
    check('the shipped kernelbase.dll and kernelbase-optin.dll both read the key; only kernelbase-optin.dll has the diagnostic and '
          'SetProcessValidCallTargets (the reason for the variant)',
          key in data and key in odata and b'ZERO_MITIGATION_POLICY enabled' in odata and b'ZERO_MITIGATION_POLICY enabled' not in data
          and b'SetProcessValidCallTargets' in odata and b'SetProcessValidCallTargets' not in data)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)

        def run(dll):
            return subprocess.run([sys.executable, str(tool), str(dll), str(shipped)], capture_output=True, text=True)

        r = run(optin)
        check('the verifier accepts the built kernelbase-optin.dll', r.returncode == 0 and 'present' in r.stdout, (r.stdout + r.stderr)[-400:])
        # the shipped file with the key's UTF-16 name changed: the same exports and machine, no key
        plain_data = data.replace(key, ('X' + MARK[1:]).encode('utf-16-le'))
        plain = t / 'plain.dll'
        plain.write_bytes(plain_data)
        r = run(plain)
        check('the verifier refuses a kernelbase without the key', r.returncode != 0 and 'no UTF-16' in r.stderr, r.stderr[-400:])
        marked = t / 'marked.dll'
        marked.write_bytes(plain_data + key + b'\0\0')
        r = run(marked)
        check('...accepts the same exports with the key\'s UTF-16 name', r.returncode == 0 and 'present' in r.stdout, (r.stdout + r.stderr)[-400:])
        other = bytearray(data)
        pe = struct.unpack_from('<I', other, 0x3c)[0]
        struct.pack_into('<H', other, pe + 4, 0x8664 if struct.unpack_from('<H', other, pe + 4)[0] != 0x8664 else 0xaa64)
        odd = t / 'other.dll'
        odd.write_bytes(bytes(other))
        r = run(odd)
        check('...and refuses another machine', r.returncode != 0 and 'machine' in r.stderr, r.stderr[-400:])
else:
    print('skip the shipped files and the verifier: no app/Madeira/arm64ec-windows/kernelbase.dll or kernelbase-optin.dll')

profiles = (root / 'build/wine12/profiles.py').read_text()
pins = (root / 'build/pins.txt').read_text().splitlines()
step = (root / 'mk/steps/5600-wine-pe.sh').read_text()
check('the build: profiles.py builds kernelbase-optin.dll from kernelbase.dll\'s process.c and kernelbase.spec of the pinned '
      'wine-pe-zero-mitigation-diag worktree, and the Wine 12 PE step names the pin',
      "('kernelbase-optin.dll', 'kernelbase.dll', 'zero-mitigation-diag', 'process.c kernelbase.spec')," in profiles
      and any(l.split()[:2] == ['wine-pe-zero-mitigation-diag', 'wine'] for l in pins)
      and 'pin:wine-pe-zero-mitigation-diag' in step and 'bash build/wine12/build-single-engine-pe.sh all' in step)
check('...and its verification refuses a variant identical to the shipped kernelbase.dll',
      "require(digest(variant) != digest(default), 'Inactive RC2 profile ' + name)" in profiles)

bridge = (root / 'app/Madeira/WineProcessBridge.m').read_text()
loop = bridge[bridge.index('if (![file hasSuffix:@"-optin.dll"]) continue;'):]
loop = loop[:loop.index('which this build does not ship as %s-optin.dll')]
check('the bridge links any <name>-optin.dll the game lists as <name>.dll (sysx64, and system32 in an ARM64EC session); kernelbase is not skipped',
      'if ([name isEqualToString:@"wer"] || [name isEqualToString:@"wintypes"]) continue;' in loop and 'kernelbase' not in loop
      and '[fm createSymbolicLinkAtPath:dst withDestinationPath:src error:nil];' in loop)

wf = (root / 'build/obj/build-definition.txt').read_text()
check('in the build the Wine 12 PE profiles (including kernelbase-optin.dll) are built and staged before verification',
      wf.index('# == mk/steps/5600-wine-pe.sh') < wf.index('# == mk/steps/5660-stage-pe.sh') < wf.index('# == mk/steps/8800-verify.sh'))

wine = Path(os.environ.get('WINE_SRC', root / 'build/src/wine-pe-zero-mitigation-diag'))
pc = wine / 'dlls/kernelbase/process.c'
if pc.exists():
    src = pc.read_text(errors='replace')
    fn = src[src.index('BOOL WINAPI /* DECLSPEC_HOTPATCH */ GetProcessMitigationPolicy('):]
    fn = fn[:fn.index('\n}\n')]
    check('the variant\'s process.c reads the key inside GetProcessMitigationPolicy and has SetProcessValidCallTargets (the code kernelbase-optin.dll carries)',
          'GetEnvironmentVariableW( L"MADEIRA_ZERO_MITIGATION_POLICY"' in src and 'zero_mitigation_policy_enabled()' in fn
          and 'BOOL WINAPI SetProcessValidCallTargets(' in src)
else:
    print('skip the Wine source pin: no %s (set WINE_SRC)' % pc)

recs = json.loads((root / 'recommended/recommendations.json').read_text())
gly = next(r for r in recs['rules'] if r['id'] == 'glyphica-typing-survival')
check('Glyphica\'s list gives the DLL from build 624 with the key', {'line': 'env.MADEIRA_OPTIN_DLLS = kernelbase', 'minBuild': 624} in gly['config'])
pol = (root / 'app/Madeira/GameRecommendationsList.swift').read_text()
case = pol.split('case "MADEIRA_OPTIN_DLLS":', 1)[1].split('case "MADEIRA_WG_VPROC":', 1)[0]
allowlist, refusal = case.split('}) else {', 1)
check('the download policy of build 624 lets a list name kernelbase (else a 624 device would refuse the whole online list); older builds '
      'never check the line (minBuild 624, checkPolicy checks only the lines a build gets)',
      '|| $0 == "kernelbase" || $0 == "dcomp" || $0 == "msvproc" || $0 == "xinputuap" || $0 == "httpapi" || $0 == "dbgcore"' in allowlist
      and 'or kernelbase, dcomp, msvproc, xinputuap, httpapi, dbgcore,' in refusal
      and 'for (j, line) in lines.enumerated() where everyLine || line.applies(build: build) {' in pol)
rules = (root / 'build/tools/autotune_rules.py').read_text()
r = rules[rules.index('"id": "chakracore-cfg-policy-failfast"'):]
r = r[:r.index('\n    },\n')]
check('the auto-tune rule gives both lines and stops once the fork\'s kernelbase was linked',
      '"lines": ["env.MADEIRA_ZERO_MITIGATION_POLICY = 1", "env.MADEIRA_OPTIN_DLLS = kernelbase"]' in r
      and 's("[WineProc] MADEIRA_OPTIN_DLLS: kernelbase.dll -> kernelbase-optin.dll")' in r)
# tools/check-optin-dlls-shipped.py: run after the extra DLLs are built, it fails the build when a named opt-in DLL is missing
tool2 = root / 'tools/check-optin-dlls-shipped.py'
with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    import importlib.util as _iu
    _s = _iu.spec_from_file_location('cods', tool2); _m = _iu.module_from_spec(_s); _s.loader.exec_module(_m)
    names = _m.wanted(root / 'recommended/recommendations.json', root / 'build/tools/autotune_rules.py')
    for n in names:
        (t / _m.shipped_as(n)).write_bytes(b'MZ')
    r_all = subprocess.run([sys.executable, str(tool2), str(t)], capture_output=True, text=True)
    (t / 'kernelbase-optin.dll').unlink()
    r_kb = subprocess.run([sys.executable, str(tool2), str(t)], capture_output=True, text=True)
    (t / 'kernelbase-optin.dll').write_bytes(b'MZ')
    (t / 'dbghelp.dll').unlink()
    r_dbg = subprocess.run([sys.executable, str(tool2), str(t)], capture_output=True, text=True)
check('the shipped-DLL check names kernelbase among what the lists and rules want, passes when every DLL is there, and fails naming '
      'kernelbase-optin.dll and its wanters when it is not', 'kernelbase' in names and r_all.returncode == 0
      and r_kb.returncode == 1 and 'kernelbase-optin.dll is not in' in r_kb.stdout and 'glyphica-typing-survival' in r_kb.stdout,
      (r_all.stdout + r_kb.stdout)[-600:])
# round 630 (agent G2 S18; build 630's first run stopped here): dbgcore has no -optin.dll, the bridge links dbgcore.dll to the
# shipped dbghelp.dll, so the check wants dbghelp.dll for it, and a folder of every *-optin.dll without dbghelp.dll fails.
check('dbgcore is provided by the shipped dbghelp.dll (the bridge\'s link), not by a dbgcore-optin.dll',
      _m.shipped_as('dbgcore') == 'dbghelp.dll' and _m.shipped_as('kernelbase') == 'kernelbase-optin.dll' and 'dbgcore' in names
      and r_dbg.returncode == 1 and 'dbghelp.dll is not in' in r_dbg.stdout and 'name dbgcore in' in r_dbg.stdout
      and 'kernelbase-optin.dll is not in' not in r_dbg.stdout, (r_dbg.stdout)[-600:])
verify_step = wf[wf.index('# == mk/steps/8800-verify.sh'):]
verify_step = verify_step[:verify_step.index('\n# == ')]
check('the build runs it after the Wine 12 PE farms and profiles are staged (a failure stops the build)',
      wf.index('# == mk/steps/5660-stage-pe.sh') < wf.index('# == mk/steps/8800-verify.sh')
      and 'python3 tools/check-optin-dlls-shipped.py app/Madeira/arm64ec-windows' in verify_step
      and '# failure: warn' not in verify_step)
check('CI runs this check', 'python3 tests/host/check-kernelbase-optin.py' in wf)
print('PASS: kernelbase-optin' if ok else 'FAIL: kernelbase-optin')
raise SystemExit(0 if ok else 1)
