#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_FEX_SHA = 0: one game's guest is told the processor has no SHA extension; no Wine or FEX runs.

Gal*Gun 2 (Steam 851890; CWFP3N, B2B7BR, build 622, iPad16,5) and Hello Neighbor (10 logs of build 574, iPhone14,5) stopped with a jump
to <heap pointer low half>0000003c (or to 0x3c itself) right after the program loaded NETAPI32.DLL; the UE4 window "The UE4-<project> Game
has crashed and will close" followed. The registers at the jump are those of OpenSSL 1.0.2's SHA-1 routine for the SHA extension (R8, R9
and R10 still hold FEX's CPUID words, among them leaf 7 EBX with bit 29 = SHA), RSP is the SHA_CTX's data block + 64 and the popped
qword is the context's `num` (60). The routine's Win64 epilogue restores RSP from a register its loop reuses. OpenSSL takes that routine
only when CPUID says the processor has the SHA extension, which BCD reports on every device (FEX's iOS host features, SupportsSHA). With
the key the app overwrites the SHA entry of FEX's host probe with 0; FEX then reports no SHA (CPUID leaf 7 EBX bit 29 clear) and emulates
any SHA instruction without the host's, and OpenSSL takes its other SHA-1 code.
"""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + str(detail)) if (detail and not cond) else ''))
    ok = ok and bool(cond)


# ---------------------------------------------------------------- the probe and the rewrite
bridge = (root / 'app/Madeira/WineProcessBridge.m').read_text()
fn = re.search(r'static void madeira_publish_host_probe\(void\)\n\{.*?\n\}\n', bridge, re.S)
body = fn.group(0) if fn else ''
m = re.search(r'\n    \{\n        const char \*shaEnv = getenv\("MADEIRA_FEX_SHA"\);\n.*?\n    \}\n', body, re.S)
check('the MADEIRA_FEX_SHA rewrite is found in madeira_publish_host_probe', m is not None)
cc = shutil.which('cc') or shutil.which('clang') or shutil.which('gcc')
if m and cc:
    harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void rewrite(char *buf)
{
''' + m.group(0) + r'''
}

/* FEX Source/Windows/Common/CPUFeatures.cpp, the iOS branch's Absent lambda */
static int absent(const char *Probe, const char *Key)
{
    size_t Len = strlen(Key);
    for (const char *p = Probe; (p = strstr(p, Key)) != NULL; p += Len) {
        int AtStart = p == Probe || p[-1] == ',';
        if (AtStart && p[Len] == '=') return p[Len + 1] == '0';
    }
    return 0;
}

static const char *keys[] = { "AFP", "FLAGM", "FLAGM2", "FCMA", "RCPC", "AES", "PMULL", "SHA", "CRC", "ATOMICS" };

int main(void)
{
    int fails = 0;
    const char *probes[] = {
        "AFP=1,FLAGM=1,FLAGM2=1,FCMA=1,RCPC=1,LRCPC2=1,AES=1,PMULL=1,SHA=1,CRC=1,ATOMICS=1,LSE2=1,LRCPC3=0,FRINTTS=1,RPRES=0,CSSC=0,MOPS=0,ECV=1,WFXT=0",
        "AFP=0,FLAGM=0,FLAGM2=0,FCMA=1,RCPC=1,LRCPC2=1,AES=1,PMULL=1,SHA=?,CRC=1,ATOMICS=1,LSE2=1,LRCPC3=?,FRINTTS=1,RPRES=?,CSSC=?,MOPS=?,ECV=?,WFXT=?",
        "AFP=?,FLAGM=1,FLAGM2=0,FCMA=1,RCPC=1,LRCPC2=1,AES=1,PMULL=1,SHA=0,CRC=1,ATOMICS=1,LSE2=1,LRCPC3=0,FRINTTS=1,RPRES=0,CSSC=0,MOPS=0,ECV=0,WFXT=0",
    };
    const char *off[] = { NULL, "1", "", "00", " 0", "0 ", "01", "no" };
    for (size_t i = 0; i < sizeof(probes) / sizeof(probes[0]); i++) {
        for (size_t j = 0; j < sizeof(off) / sizeof(off[0]); j++) {
            char buf[256];
            snprintf(buf, sizeof(buf), "%s", probes[i]);
            if (off[j]) setenv("MADEIRA_FEX_SHA", off[j], 1); else unsetenv("MADEIRA_FEX_SHA");
            rewrite(buf);
            if (strcmp(buf, probes[i])) { printf("FAIL value '%s' changed probe %zu: %s\n", off[j] ? off[j] : "(unset)", i, buf); fails++; }
        }
        char buf[256];
        snprintf(buf, sizeof(buf), "%s", probes[i]);
        setenv("MADEIRA_FEX_SHA", "0", 1);
        rewrite(buf);
        if (strlen(buf) != strlen(probes[i])) { printf("FAIL the length changed: %s\n", buf); fails++; }
        size_t diff = 0;
        for (size_t k = 0; probes[i][k]; k++) diff += buf[k] != probes[i][k];
        if (diff != (strstr(probes[i], "SHA=0") ? 0u : 1u)) { printf("FAIL %zu characters changed in probe %zu: %s\n", diff, i, buf); fails++; }
        if (!strstr(buf, ",SHA=0,")) { printf("FAIL no SHA=0 in probe %zu: %s\n", i, buf); fails++; }
        for (size_t k = 0; k < sizeof(keys) / sizeof(keys[0]); k++) {
            int want = strcmp(keys[k], "SHA") ? absent(probes[i], keys[k]) : 1;
            if (absent(buf, keys[k]) != want) { printf("FAIL FEX reads %s as %s in probe %zu\n", keys[k], want ? "present" : "absent", i); fails++; }
        }
    }
    if (!fails) puts("rewrite-ok");
    return fails != 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        (t / 'h.c').write_text(harness)
        b = subprocess.run([cc, '-std=c11', '-Wall', '-Werror', '-o', str(t / 'h'), str(t / 'h.c')], capture_output=True, text=True)
        check('the rewrite compiles on the host', b.returncode == 0, b.stderr[-1500:])
        if b.returncode == 0:
            r = subprocess.run([str(t / 'h')], capture_output=True, text=True)
            check('only the exact value 0 acts; it turns SHA=1 and SHA=? into SHA=0 in place, and FEX\'s parser then reads SHA absent and '
                  'every other feature as before', r.returncode == 0 and 'rewrite-ok' in r.stdout, r.stdout + r.stderr)
elif not cc:
    print('skip the host compile: no C compiler')


print('PASS: SHA extension hidden per game' if ok else 'FAIL: SHA extension hidden per game')
sys.exit(0 if ok else 1)
