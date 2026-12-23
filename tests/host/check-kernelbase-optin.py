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
"""
from pathlib import Path
import struct, subprocess, sys, tempfile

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
    key = MARK.encode('utf-16-le')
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
print('PASS: kernelbase-optin' if ok else 'FAIL: kernelbase-optin')
raise SystemExit(0 if ok else 1)
