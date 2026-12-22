#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A tessellation or geometry mesh pipeline that did not compile: its draws are dropped (madeira-bcd, round 626, agent T S2).

Batman: Arkham City (9AGR39 = 1WAGW3, AE9TXK, build 623, iPad17,2) played 65 s, then a tessellation mesh pipeline failed to compile
("Total mesh size (33792) exceeds the maximum mesh size allowed (32768)"); its encoder lambda bound nothing, the draws that followed
were encoded as mesh draws anyway and the driver faulted in drawMeshThreadgroups. The dxmt submodule (or $DXMT_SRC_DIR) and the
d3d11-src worktree (build/src/dxmt-d3d11-src, d3d11-src.dll) record "no pipeline" per kind in ArgumentEncodingContext and return from
the four tessellation and the four geometry draw lambdas while it is set; this check reads both. SKIP of a source that does not exist.
"""
import os
import pathlib
import sys

R = pathlib.Path(__file__).resolve().parents[2]
ok = True


def check(name, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + name)
    if not cond:
        ok = False
        if detail:
            print('     ' + str(detail)[:1500])


wf = (R / 'build/obj/build-definition.txt').read_text()
check('the build runs this check', 'python3 tests/host/check-dxmt-tess-pso-failed.py' in wf)


def check_source(label, src):
    cpp_src, hpp_src = src / 'd3d11/d3d11_context_impl.cpp', src / 'dxmt/dxmt_context.hpp'
    if not (cpp_src.exists() and hpp_src.exists()):
        print(f'SKIP {label}: no dxmt sources at {src}')
        return
    s = cpp_src.read_text()
    h = hpp_src.read_text()
    check(f'{label}: ArgumentEncodingContext has the two flags, false by default',
          'bool tess_pso_failed = false;' in h and 'bool gs_pso_failed = false;' in h)

    def body(name, until):
        f = s[s.index('  ' + name + '(\n'):]
        return f[:f.index(until)]

    for name in ('TessellationDraw', 'TessellationDrawIndexed', 'TessellationDrawIndirect', 'TessellationDrawIndexedIndirect'):
        f = body(name, '\n  }\n')
        lam = f[f.index('(ArgumentEncodingContext &enc) {'):]
        first = lam.split('\n')[1].strip()
        check(f'{label}: {name}: the encoder lambda returns first thing when the tessellation pipeline is missing',
              first.startswith('if (enc.tess_pso_failed) return;'), first)
    for name in ('GeometryDraw', 'GeometryDrawIndexed', 'GeometryDrawIndirect', 'GeometryDrawIndexedIndirect'):
        f = body(name, '\n  }\n')
        lam = f[f.index('(ArgumentEncodingContext &enc) {'):]
        first = lam.split('\n')[1].strip()
        check(f'{label}: {name}: the encoder lambda returns first thing when the geometry pipeline is missing',
              first.startswith('if (enc.gs_pso_failed) return;'), first)
    ts = s[s.index('FinalizeTessellationRenderPipeline() {'):]
    ts = ts[:ts.index('cmdbuf_state = CommandBufferState::TessellationRenderPipelineReady;')]
    check(f'{label}: the tessellation pipeline lambda sets the flag from the pipeline state before it decides, and says so when missing',
          ts.index('enc.tess_pso_failed = !GraphicsPipeline.PipelineState;') < ts.index('if (!GraphicsPipeline.PipelineState) {')
          and 'madeira_mesh_pso_missing("tessellation");' in ts and 'cmd.pso = GraphicsPipeline.PipelineState;' in ts)
    gs = s[s.index('FinalizeGeometryRenderPipeline() {'):]
    gs = gs[:gs.index('cmdbuf_state = CommandBufferState::GeometryRenderPipelineReady;')]
    check(f'{label}: the geometry pipeline lambda does the same for its flag',
          gs.index('enc.gs_pso_failed = !GraphicsPipeline.PipelineState;') < gs.index('if (!GraphicsPipeline.PipelineState) {')
          and 'madeira_mesh_pso_missing("geometry");' in gs and 'cmd.pso = GraphicsPipeline.PipelineState;' in gs)
    helper = s[s.index('static inline void madeira_mesh_pso_missing(const char *kind)'):]
    helper = helper[:helper.index('\n}\n')]
    check(f'{label}: the [mesh-skip] ml870 line is capped (once, then every 1024th)', '[mesh-skip] ml870 ' in helper
          and '(n == 1 || (n & 0x3FF) == 0)' in helper)


check_source('dxmt', pathlib.Path(os.environ.get('DXMT_SRC_DIR', R / 'dxmt')) / 'src')
check_source('d3d11-src.dll (64-bit games, env.MADEIRA_D3D11_SRC = 1)', R / 'build/src/dxmt-d3d11-src/src')
check('the IPA is refused when no 64-bit d3d11.dll carries it',
      any('"[mesh-skip] ml870 "' in line for line in wf.splitlines() if line.strip().startswith('for m in "[copy-structure-count] skipped #"')))
rules = (R / 'build/tools/autotune_rules.py').read_text()
rule = rules[rules.index('"id": "tessellation-mesh-pso-failed"'):] if '"id": "tessellation-mesh-pso-failed"' in rules else ''
rule = rule[:rule.index('\n    },')] if rule else ''
check('auto-tune knows the crash of the builds before it (fixedIn 626)', '"fixedIn": 626' in rule
      and 'exceeds the maximum mesh size allowed' in rule and '[mesh-skip] ml870' in rule, rule[:300])
check('the fixture proves the rule', (R / 'tests/fixtures/autotune/batman-arkham-city-tess-pso-2026-10-31.expect').exists())
print('PASS: DXMT mesh pipeline failures' if ok else 'FAILED: DXMT mesh pipeline failures')
sys.exit(0 if ok else 1)
