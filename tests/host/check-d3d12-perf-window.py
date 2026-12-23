#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 125hz
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
# Modified for BCD on 2026-12-15 to exercise the command-buffer interval check.
"""mad_perf_cb() keeps invalid GPU intervals out of both busy totals and counts overlapping intervals and CPU wait."""
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
src = (ROOT / 'madeira-d3d12/src/pe/madeira_d3d12.c').read_text(encoding='utf-8', errors='replace')
start = src.index('static void mad_perf_present(void) {')
cb_start = src.index('static void mad_perf_cb(')
cb = src[cb_start:start]
harness = r'''
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <string.h>
typedef uint64_t obj_handle_t, UINT64;
typedef uintptr_t ULONG_PTR;
struct madeira_ctl_args { unsigned op, ret; UINT64 ptr, len; };
struct mad_cbmeta { obj_handle_t cb; unsigned lists; UINT64 cmds; };
struct sample { UINT64 cb; double start, end; };
static double first, last;
static unsigned success = 1, messages;
static long g_perf_cbs;
static int g_perf_enabled = 1;
static double g_perf_wait_s, g_perf_gpu_sum, g_perf_gpu_union, g_perf_first_start, g_perf_last_end;
static int mad_cfg_int_pe(const char *unused, int value) { (void)unused; return value; }
static void MadeiraCtl(struct madeira_ctl_args *args)
{
    assert(args->op == 3 && args->len == sizeof(struct sample));
    const struct sample times = {7, first, last};
    memcpy((void *)(uintptr_t)args->ptr, &times, sizeof(times));
    args->ret = success;
}
static void mad_perf_lock(void) {}
static void mad_perf_unlock(void) {}
static int mad_cbmeta_take(obj_handle_t cb, struct mad_cbmeta *metadata) { (void)cb; (void)metadata; return 0; }
static void d3d12_log(const char *format, ...) { (void)format; ++messages; }
'''
cases = r'''
static void record(double start, double end)
{
    first = start; last = end;
    mad_perf_cb(7, 0.25);
}
int main(void)
{
    record(0.0, 1312503.3306);
    record(0.0, 0.0);
    record(-1.0, 2.0);
    record(NAN, 4.0);
    record(4.0, INFINITY);
    record(3.0, 2.0);
    assert(!g_perf_gpu_sum && !g_perf_gpu_union && !g_perf_last_end && !g_perf_first_start && !messages);
    record(2.0, 2.5);
    record(2.25, 2.75);
    assert(g_perf_gpu_sum == 1.0 && g_perf_gpu_union == 0.75 && g_perf_first_start == 2.0 && messages == 2);
    success = 0;
    record(2.75, 3.0);
    assert(g_perf_gpu_sum == 1.0 && g_perf_gpu_union == 0.75 && g_perf_last_end == 2.75 && messages == 2);
    assert(g_perf_cbs == 9 && g_perf_wait_s == 2.25);
}
'''
with tempfile.TemporaryDirectory(prefix='bcd-d3d12-perf-') as directory:
    path = Path(directory) / 'intervals.c'
    binary = path.with_suffix('')
    path.write_text(harness + cb + cases)
    subprocess.run(['clang', '-std=c11', '-Wall', '-Wextra', '-Werror', str(path), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
