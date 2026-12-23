#!/usr/bin/env python3
"""[perf] replay split (madeira_d3d12.c, bcd.cfg replay-split = 1); no Wine runs.

Red Dead Redemption 2 (build 460, log 2026-10-08 23:59:11) spent 31-60 ms of
a 38-72 ms open-world frame in ExecuteCommandLists with the GPU 24-34 % busy,
and the encode split explained only ~8 ms of it. The replay split times
ExecuteCommandLists by step and command kind.

Compiles mad_rs_bucket against the real command enum and checks every kind
has a bucket the line names.
Needs python3 and a C compiler (CC, default cc).
"""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
src = (root / 'madeira-d3d12/src/pe/madeira_d3d12.c').read_text()

enum = src[src.index('enum mad_ck {'):]
enum = enum[:enum.index('};') + 2]
kinds = list(dict.fromkeys(re.findall(r'\b(MC_[A-Z0-9_]+)\b', enum)))
names = src[src.index('enum { RS_LOCK,'):src.index('static volatile LONG64 g_rs_t[RS_N];')]
bucket = src[src.index('static int mad_rs_bucket(enum mad_ck k) {'):]
bucket = bucket[:bucket.index('\n}\n') + 3]

harness = '#include <stdio.h>\n' + enum + '\n' + names + bucket + r'''
int main(void)
{
''' + ''.join(f'    printf("{k} %s\\n", g_rs_names[mad_rs_bucket({k})]);\n' for k in kinds) + r'''
    return 0;
}
'''

cc = os.environ.get('CC', 'cc')
with tempfile.TemporaryDirectory(prefix='madeira-replay-split-') as directory:
    c = Path(directory) / 'r.c'
    exe = Path(directory) / 'r'
    c.write_text(harness)
    build = subprocess.run([cc, '-std=gnu11', '-Wall', '-Werror', '-Wno-unused-function', '-Wno-unused-variable',
                            '-o', str(exe), str(c)], capture_output=True, text=True)
    assert build.returncode == 0, build.stdout + build.stderr + harness
    out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout
got = dict(line.split(' ', 1) for line in out.splitlines())
assert set(got) == set(kinds), (set(kinds) - set(got))
expect = {
    'MC_DRAW': 'draw', 'MC_DRAW_INDEXED': 'draw', 'MC_DRAW_INDIRECT': 'indirect',
    'MC_DRAW_INDEXED_INDIRECT': 'indirect', 'MC_DISPATCH_INDIRECT': 'indirect', 'MC_DISPATCH': 'dispatch',
    'MC_COPY_BB': 'copy', 'MC_COPY_B2T': 'copy', 'MC_COPY_T2B': 'copy', 'MC_COPY_T2T': 'copy', 'MC_RESOLVE': 'copy',
    'MC_WBI': 'copy',   # WriteBufferImmediate is written by a 4-byte blit copy
    'MC_CLEAR_RT': 'clear', 'MC_CLEAR_DS': 'clear', 'MC_FILL_BB': 'clear', 'MC_FILL_TEX': 'clear',
    'MC_BARRIER': 'barrier', 'MC_RTS': 'targets', 'MC_QUERY_BEGIN': 'query', 'MC_QUERY_END': 'query',
    'MC_QUERY_RESOLVE': 'query',
}
for k, v in got.items():
    assert v == expect.get(k, 'state'), (k, v)
print(f'PASS: all {len(kinds)} command kinds map to a named bucket (draws, copies, clears, barriers, ... the rest is state)')
