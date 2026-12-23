#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Run the real anonymous-alias LDADDAL word emulator, including concurrent adds.

GTBQHV / DCE9MT / 9X8JNF (Slay the Spire 2, build 600) first fault on b8f50106,
LDADDAL W21,W6,[X8], with an existing writable alias. Only this previously
undecoded 32-bit AL family is enabled ONLY with MADEIRA_ANON_LDADDAL32=1;
default off, and clearing the variable in the same process, keep the old path. Invalid encodings,
registers and addresses decline without writing. No Wine or device is run.
"""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / 'build/ntdll-unix/signal_arm64_ios.c').read_text()
start = source.index('static int ios_mach_emulate_ldaddal32(')
end = source.index('\n}\n', start) + 3
get_start = source.index('static int ios_anon_ldaddal32_on(void)')
get_end = source.index('\n}\n', get_start) + 3
helper = source[get_start:get_end] + '\n' + source[start:end]
harness = r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <pthread.h>
#include <stdlib.h>
''' + helper + r'''
static uint32_t word __attribute__((aligned(16)));
static uint64_t returns[4];
static void *increment(void *arg) {
    uintptr_t id = (uintptr_t)arg;
    uint64_t g[29] = {0};
    g[21] = 1;
    for (int i = 0; i < 40000; ++i) {
        if (!ios_mach_emulate_ldaddal32(0xb8f50106u, (uintptr_t)&word, g)) return (void *)1;
        returns[id] += g[6];
    }
    return 0;
}
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d\n", __LINE__); return 1; } } while (0)
int main(void) {
    uint64_t g[29], before[29];
    for (int i = 0; i < 29; ++i) g[i] = 0xaaaa000000000000ull + i;
    g[21] = 0xffffffff00000003ull;
    memcpy(before, g, sizeof g);
    word = 0xfffffffeu;
    CHECK(!unsetenv("MADEIRA_ANON_LDADDAL32"));
    CHECK(!ios_mach_emulate_ldaddal32(0xb8f50106u, (uintptr_t)&word, g));
    CHECK(word == 0xfffffffeu && !memcmp(g, before, sizeof g));
    const char *off[] = {"", "0", "true", "yes", "2", "01", "1x"};
    for (unsigned i = 0; i < sizeof off / sizeof *off; ++i) {
        CHECK(!setenv("MADEIRA_ANON_LDADDAL32", off[i], 1));
        CHECK(!ios_mach_emulate_ldaddal32(0xb8f50106u, (uintptr_t)&word, g));
        CHECK(word == 0xfffffffeu && !memcmp(g, before, sizeof g));
    }
    CHECK(!setenv("MADEIRA_ANON_LDADDAL32", "1", 1));
    CHECK(ios_mach_emulate_ldaddal32(0xb8f50106u, (uintptr_t)&word, g));
    CHECK(word == 1 && g[6] == 0xfffffffeull);
    for (int i = 0; i < 29; ++i) CHECK(i == 6 || g[i] == before[i]);
    /* Same proven instruction family, other register operands in this round. */
    word = 10; g[25] = 4;
    CHECK(ios_mach_emulate_ldaddal32(0xb8f90366u, (uintptr_t)&word, g));
    CHECK(word == 14 && g[6] == 10); /* Jetboard Joust: W25,W6,[X27] */
    word = 20; g[22] = 7;
    CHECK(ios_mach_emulate_ldaddal32(0xb8f60106u, (uintptr_t)&word, g));
    CHECK(word == 27 && g[6] == 20); /* Quaver: W22,W6,[X8] */
    /* Source and destination overlap: read the operand before replacing W21. */
    word = 7; g[21] = 9;
    CHECK(ios_mach_emulate_ldaddal32((0xb8f50106u & ~31u) | 21u, (uintptr_t)&word, g));
    CHECK(word == 16 && g[21] == 7);
    /* WZR as source adds zero; WZR as destination discards the old value. */
    word = 11; g[6] = 99;
    CHECK(ios_mach_emulate_ldaddal32((0xb8f50106u & ~(31u << 16)) | (31u << 16), (uintptr_t)&word, g));
    CHECK(word == 11 && g[6] == 11);
    g[21] = 5; memcpy(before, g, sizeof g);
    CHECK(ios_mach_emulate_ldaddal32((0xb8f50106u & ~31u) | 31u, (uintptr_t)&word, g));
    CHECK(word == 16 && !memcmp(before, g, sizeof g));
    const uint32_t refuse[] = {
        0xf8f50106u, /* X-width */
        0x38f50106u, 0x78f50106u, /* byte / halfword */
        0xb8350106u, 0xb8b50106u, 0xb8750106u, /* non-AL orderings */
        0xb8f51106u, 0xb8f58106u, /* LDCLR / SWP */
        0xc8e8ff60u, 0xf9000000u, /* CAS / STR */
        (0xb8f50106u & ~(31u << 16)) | (29u << 16),
        (0xb8f50106u & ~31u) | 30u,
    };
    memcpy(before, g, sizeof g);
    for (unsigned i = 0; i < sizeof refuse / sizeof *refuse; ++i) {
        CHECK(!ios_mach_emulate_ldaddal32(refuse[i], (uintptr_t)&word, g));
        CHECK(word == 16 && !memcmp(before, g, sizeof g));
    }
    CHECK(!ios_mach_emulate_ldaddal32(0xb8f50106u, 0, g));
    CHECK(!ios_mach_emulate_ldaddal32(0xb8f50106u, (uintptr_t)&word + 1, g));
    CHECK(word == 16 && !memcmp(before, g, sizeof g));
    pthread_t threads[4]; word = 0;
    for (uintptr_t i = 0; i < 4; ++i) CHECK(!pthread_create(&threads[i], 0, increment, (void *)i));
    for (int i = 0; i < 4; ++i) { void *result; CHECK(!pthread_join(threads[i], &result) && !result); }
    CHECK(word == 160000);
    /* Every fetch-add returned a distinct old value, not just a final total. */
    CHECK(returns[0] + returns[1] + returns[2] + returns[3] == 159999ull * 160000 / 2);
    /* The gate is read on every call: without the variable the same host
     * process goes back to the old path. */
    CHECK(!unsetenv("MADEIRA_ANON_LDADDAL32"));
    memcpy(before, g, sizeof g);
    CHECK(!ios_mach_emulate_ldaddal32(0xb8f50106u, (uintptr_t)&word, g));
    CHECK(word == 160000 && !memcmp(before, g, sizeof g));
    puts("PASS: atomic LDADDAL word semantics, refusal, concurrency and the default-off gate");
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='bcd-anon-ldadd-') as tmp:
    path = Path(tmp)
    (path / 'check.c').write_text(harness)
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-D_POSIX_C_SOURCE=200809L', '-Wall', '-Wextra', '-Werror',
                    '-pthread', str(path / 'check.c'), '-o', str(path / 'check')], check=True)
    subprocess.run([str(path / 'check')], check=True)
