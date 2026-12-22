#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""FEX CPUID opt-in: leaf 1 reports DE and PSE (round 626, agent G1 S7; Burnout Paradise AQY7NM, 7MSNGW); value 2 adds 1 GB pages.

FEX's Function_01h reports CPUID.1:EDX bits 2 (DE) and 3 (PSE) as 0, which no real x86 processor does; Burnout Paradise tests
bit 2 and stops with its own "CPU Error" box. Both xtajit builds (build/src/fex-xtajit64 and build/src/fex-xtajit-wow64) report
both as 1 when the process has MADEIRA_FEX_CPUID_CLASSIC=1 (exactly "1"), and change nothing otherwise. Exactly "2" also reports
CPUID.80000001h:EDX bit 26 (1 GB pages): the three bits FEX's own project turned on for every program (FEX-Emu 9365e6240, on
Madeira's fork as e0f03c4e1); in BCD they stay opt-in.

Checks: both xtajit builds carry the same CPUID.cpp; against the FEX submodule's CPUID.cpp only the helper is added and only the
two EDX lines of Function_01h and the 1 GB line of Function_8000_0001h change; the helper and both EDX expressions, cut from the
xtajit64 and the submodule's file and compiled on the host, give the submodule's values for the key unset, "", "0", "yes", "11",
"1 ", "3", "22", the submodule's leaf 1 value | 0xC for "1" (leaf 0x80000001 unchanged) and both that and bit 26 for "2" (read
once, one log line); the list policy (0, 1 or 2), the catalog, Burnout Paradise's row, auto-tune's rule and its fixture; CI.
"""
from pathlib import Path
import difflib, json, os, re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + str(detail)[:1500]) if (detail and not cond) else ''))
    ok = ok and bool(cond)


CPUID = 'FEXCore/Source/Interface/Core/CPUID.cpp'
cpuid = root / 'build/src/fex-xtajit64' / CPUID
stock = root / 'FEX' / CPUID
HEAD = 'FEXCore::CPUID::FunctionResults CPUIDEmu::Function_01h(uint32_t Leaf) const {'


HEAD_EXT = 'FEXCore::CPUID::FunctionResults CPUIDEmu::Function_8000_0001h(uint32_t Leaf) const {'


def edx_of(text, head=HEAD):
    f = text[text.index(head):]
    f = f[:f.index('\n}\n')]
    e = f[f.index('  Res.edx = '):]
    return e[:e.index(';') + 1]


cxx = shutil.which('c++') or shutil.which('clang++')
before = stock.read_text()
once = cpuid.read_text()
check('the wow64 build carries the same CPUID.cpp', (root / 'build/src/fex-xtajit-wow64' / CPUID).read_text() == once)
a, b = before.splitlines(), once.splitlines()
ops = [o for o in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if o[0] != 'equal']
changed = [(o[0], a[o[1]:o[2]], b[o[3]:o[4]]) for o in ops]
check('only the helper is inserted (before Function_01h) and only the DE and PSE lines and the 1 GB pages line change',
      len(ops) == 3 and ops[0][0] == 'insert' and b[ops[0][4]] == HEAD and ops[1][0] == 'replace' and ops[2][0] == 'replace'
      and [l.strip() for l in changed[1][1]] == ['(0 << 2) |  // Debugging extensions', '(0 << 3) |  // Page size extension']
      and [l.strip() for l in changed[1][2]] == [
          '((MadeiraCpuidClassic() ? 1u : 0u) << 2) |  // Debugging extensions (madeira-bcd: MADEIRA_FEX_CPUID_CLASSIC=1 or 2)',
          '((MadeiraCpuidClassic() ? 1u : 0u) << 3) |  // Page size extension (madeira-bcd: MADEIRA_FEX_CPUID_CLASSIC=1 or 2)']
      and [l.strip() for l in changed[2][1]] == ['(0 << 26) |                               // 1 gigabit pages']
      and [l.strip() for l in changed[2][2]] == ['((MadeiraCpuidClassic() == 2 ? 1u : 0u) << 26) | // 1 gigabit pages (madeira-bcd: MADEIRA_FEX_CPUID_CLASSIC=2)']
      and once.index(HEAD_EXT) < once.index('<< 26) | // 1 gigabit pages') < once.index('\n}\n', once.index(HEAD_EXT)), changed)
helper = once[once.index('static uint32_t MadeiraCpuidClassic() {'):]
helper = helper[:helper.index('\n}\n') + 3]
check('the helper reads the key once and accepts exactly "1" and exactly "2"', 'static const uint32_t Level = [] {' in helper
      and "(Env && (Env[0] == '1' || Env[0] == '2') && Env[1] == '\\0') ? static_cast<uint32_t>(Env[0] - '0') : 0u" in helper
      and helper.count('getenv(') == 1)
check('...and the line for "1" is the one auto-tune\'s rule looks for, unchanged',
      '"[fex-cpuid] MADEIRA_FEX_CPUID_CLASSIC=1: CPUID leaf 1 reports DE and PSE (EDX bits 2 and 3)"' in helper)
harness = r'''
#include <cstdint>
#include <cstdio>
#include <cstdlib>
static int g_logs;
namespace LogMan { namespace Msg { template <typename... A> void IFmt(const char*, A...) { g_logs++; } } }
''' + helper + r'''
struct R { uint32_t edx; };
static const uint32_t SUPPORTS_RDTSCP = 1;
static struct { struct { uint32_t Supports3DNow; } HostFeatures; } g_ctx, *CTX = &g_ctx;
static uint32_t old_edx() { R Res {}; ''' + edx_of(before) + r''' return Res.edx; }
static uint32_t new_edx() { R Res {}; ''' + edx_of(once) + r''' return Res.edx; }
static uint32_t old_ext() { R Res {}; ''' + edx_of(before, HEAD_EXT) + r''' return Res.edx; }
static uint32_t new_ext() { R Res {}; ''' + edx_of(once, HEAD_EXT) + r''' return Res.edx; }
int main() {
  uint32_t a = new_edx(), b = new_edx(), x = new_ext(), y = new_ext();
  printf("%08x %08x %08x %d %08x %08x %08x\n", old_edx(), a, b, g_logs, old_ext(), x, y);
  return 0;
}
'''
if cxx:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / 't.cpp'
        src.write_text(harness)
        exe = Path(tmp) / 't'
        r = subprocess.run([cxx, '-std=c++20', '-O1', '-Wall', '-Werror', '-o', str(exe), str(src)], capture_output=True, text=True)
        check('the helper and both EDX expressions compile on the host', r.returncode == 0, r.stderr[-2000:])
        if r.returncode == 0:
            env0 = {k: v for k, v in os.environ.items() if k != 'MADEIRA_FEX_CPUID_CLASSIC'}
            for value in (None, '', '0', 'yes', '11', '1 ', '3', '22', '2 ', '1', '2'):
                env = dict(env0)
                if value is not None:
                    env['MADEIRA_FEX_CPUID_CLASSIC'] = value
                out = subprocess.run([str(exe)], capture_output=True, text=True, env=env).stdout.split()
                old, n1, n2, logs = int(out[0], 16), int(out[1], 16), int(out[2], 16), int(out[3])
                xold, x1, x2 = int(out[4], 16), int(out[5], 16), int(out[6], 16)
                if value == '1':
                    check('key "1": leaf 1 EDX is the FEX submodule value with DE and PSE set (0x%08x -> 0x%08x), leaf 0x80000001 as in the FEX submodule, one log line' % (old, n1),
                          n1 == n2 == old | 0xC and old & 0xC == 0 and x1 == x2 == xold and logs == 1, out)
                elif value == '2':
                    check('key "2": leaf 1 as for "1", and leaf 0x80000001 EDX with 1 GB pages set (0x%08x -> 0x%08x), one log line' % (xold, x1),
                          n1 == n2 == old | 0xC and x1 == x2 == xold | (1 << 26) and xold & (1 << 26) == 0 and logs == 1, out)
                else:
                    check('key %s: both leaves bit for bit the FEX submodule values (0x%08x, 0x%08x), no log line' % ('unset' if value is None else repr(value), old, xold),
                          n1 == n2 == old and x1 == x2 == xold and logs == 0, out)
else:
    print('skip the host run: no c++ compiler')
pol = (root / 'app/Madeira/GameRecommendationsList.swift').read_text()
check('a list may set the key: 0, 1 or 2', '"MADEIRA_FEX_CPUID_CLASSIC"' in pol and re.search(r'case [^\n]*"MADEIRA_FEX_CPUID_CLASSIC"', pol) is not None
      and 'guard value == "0" || value == "1" || value == "2" else {\n                    throw RecommendationsError.policy("\\(path): MADEIRA_FEX_CPUID_CLASSIC is 0, 1 or 2")' in pol)
cat = (root / 'app/Madeira/ConfigCatalog.generated.swift').read_text()
gen = (root / 'build/tools/gen-config-catalog.py').read_text()
centry = gen[gen.index('"env.MADEIRA_FEX_CPUID_CLASSIC": {'):]
centry = centry[:centry.index('"sources"')]
check('the catalog documents it, off by default, with its two levels',
      '"kind": "int", "default": "0"' in centry and '("", "Off"), ("1", ' in centry and '("2", ' in centry
      and re.search(r'key: "env\.MADEIRA_FEX_CPUID_CLASSIC"[^\n]*defaultValue: "0"', cat) is not None, centry[:300])
recs = json.loads((root / 'recommended/recommendations.json').read_text())
bp = next((r for r in recs['rules'] if r['id'] == 'burnout-paradise'), None)
carriers = sorted(r['id'] for r in recs['rules'] if any('MADEIRA_FEX_CPUID_CLASSIC' in (c['line'] if isinstance(c, dict) else c) for c in r['config']))
check('only Burnout Paradise\'s row sets it, from build 626, for any copy of the game',
      carriers == ['burnout-paradise'] and bp is not None and {'line': 'env.MADEIRA_FEX_CPUID_CLASSIC = 1', 'minBuild': 626} in bp['config']
      and {'name': 'burnoutparadise.exe'} in bp['match']['programs'], carriers)
rules = (root / 'build/tools/autotune_rules.py').read_text()
r = rules[rules.index('"id": "fex-cpuid-classic-sse2-box"'):] if '"id": "fex-cpuid-classic-sse2-box"' in rules else ''
r = r[:r.index('\n    },')] if r else ''
check('auto-tune adds the line after the game\'s CPU Error box', '"lines": ["env.MADEIRA_FEX_CPUID_CLASSIC = 1"]' in r
      and 'This machine does not support the SSE2 Command Set' in r and '[fex-cpuid] MADEIRA_FEX_CPUID_CLASSIC=1' in r, r[:400])
exp = root / 'tests/fixtures/autotune/burnout-paradise-cpu-error-2026-10-30.expect'
check('the fixture is there and expects the line', exp.is_file() and json.loads(exp.read_text()).get('next') == ['env.MADEIRA_FEX_CPUID_CLASSIC = 1'])
wf = (root / 'build/obj/build-definition.txt').read_text()
check('CI runs this check', 'python3 tests/host/check-fex-cpuid-classic.py' in wf)
print('PASS: FEX CPUID classic bits' if ok else 'FAILED: FEX CPUID classic bits')
sys.exit(0 if ok else 1)
