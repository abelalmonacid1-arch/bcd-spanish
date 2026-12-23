#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Opt-in ID3D12PipelineState::GetCachedBlob of the D3D12 runtime; no device.

madeira-d3d12/src/pe/madeira_d3d12.c, block "ID3D12PipelineState::GetCachedBlob": with bcd.cfg / game file
d3d12-pso-cached-blob = 1 the call answers a 16-byte blob (a magic and reserved zeros) instead of the generated
stub's E_NOTIMPL. Resident Evil Requiem's demo (Steam 4459100, re9demo.exe; Send Logs E952YC, SAG071, 0FEAMR,
PTSY5G, build 592, iPhone18,3) creates its first two pipelines, calls GetCachedBlob ("[madeira-d3d12] unimplemented:
ID3D12PipelineState::GetCachedBlob") and in the same instant calls an unimplemented comctl32 ordinal (345: its
fatal-error dialog), ending with 0x80000100. The runtime answers D3D12_FEATURE_SHADER_CACHE with
D3D12_SHADER_CACHE_SUPPORT_SINGLE_PSO, which promises the call. 37 other D3D12 sessions of the logs (GTA V Enhanced,
RDR2, Ghost of Tsushima, Horizon Zero Dawn, Spider-Man: Miles Morales...) never make it, so the default stays the stub.

  * cuts the function and its switch (between "psoblob-test:begin" and "psoblob-test:end" for the blob, and the two
    functions by name), compiles them on the host against stand-ins and runs them: switch unset, 0, empty, 2, "yes":
    the stub is called with the same arguments, the log says nothing and the out pointer is untouched; switch 1: the
    blob is 16 bytes, "MADPSOC1" and eight zeros, the log says so once, a NULL out pointer is E_POINTER and the stub
    is not called.

The run is skipped when no host C compiler is found.
"""
import pathlib, shutil, subprocess, sys, tempfile

R = pathlib.Path(__file__).resolve().parents[2]
SRC = (R / "madeira-d3d12/src/pe/madeira_d3d12.c").read_text()
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok = ok and bool(cond)


def cut(sig):
    i = SRC.index(sig)
    j = SRC.index("{", i)
    depth = 0
    for k in range(j, len(SRC)):
        if SRC[k] == "{":
            depth += 1
        elif SRC[k] == "}":
            depth -= 1
            if depth == 0:
                return SRC[i:k + 1]
    raise SystemExit("unbalanced " + sig)


# --- the function on the host ----------------------------------------------
cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
b = SRC.index("/* psoblob-test:begin */")
e = SRC.index("/* psoblob-test:end */")
HARNESS = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef long HRESULT; typedef size_t SIZE_T;
#define S_OK ((HRESULT)0)
#define E_NOTIMPL ((HRESULT)0x80004001L)
#define E_POINTER ((HRESULT)0x80004003L)
#define STDMETHODCALLTYPE
typedef struct ID3D10Blob { unsigned char *data; SIZE_T size; } ID3D10Blob;
typedef ID3D10Blob ID3DBlob;
typedef struct ID3D12PipelineState { int unused; } ID3D12PipelineState;
#define MAD_PSOBLOB_MAGIC "MADPSOC1"
#define MAD_PSOBLOB_SIZE 16

static int g_stub_calls, g_log_calls, g_cfg_reads;
static ID3D12PipelineState *g_stub_this; static ID3DBlob **g_stub_blob;
static HRESULT stub_ID3D12PipelineState_GetCachedBlob(ID3D12PipelineState *This, ID3DBlob **blob) {
    g_stub_calls++; g_stub_this = This; g_stub_blob = blob; return E_NOTIMPL;
}
static long long mad_cfg_int_pe(const char *key, long long dflt) {
    const char *v = getenv("PSOBLOB_KEY");
    g_cfg_reads++;
    if (strcmp(key, "d3d12-pso-cached-blob")) { puts("FAIL: another key was read"); exit(1); }
    return v ? atoll(v) : dflt;
}
static void d3d12_log(const char *fmt, ...) { (void)fmt; g_log_calls++; }
static HRESULT mad_make_blob(const void *bytes, SIZE_T n, ID3D10Blob **out) {
    ID3D10Blob *b = calloc(1, sizeof *b);
    b->data = malloc(n); memcpy(b->data, bytes, n); b->size = n; *out = b; return S_OK;
}
''' + SRC[b:e] + r'''''' + cut("static int mad_psoblob_on(void)") + "\n" + cut("static HRESULT STDMETHODCALLTYPE pso_GetCachedBlob(ID3D12PipelineState *This, ID3DBlob **blob)") + r'''

#define T(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); return 1; } } while (0)
int main(void) {
    const char *k = getenv("PSOBLOB_KEY");
    int on = k && atoll(k) != 0;
    ID3D12PipelineState pso; ID3DBlob *blob = (ID3DBlob *)0x1234; HRESULT hr;
    /* the blob helper */
    { unsigned char buf[MAD_PSOBLOB_SIZE + 1]; memset(buf, 0xAA, sizeof buf); mad_psoblob_fill(buf);
      T(!memcmp(buf, "MADPSOC1", 8)); { int i; for (i = 8; i < 16; i++) T(buf[i] == 0); } T(buf[16] == 0xAA); }
    if (!on) {
        hr = pso_GetCachedBlob(&pso, &blob);
        T(hr == E_NOTIMPL); T(g_stub_calls == 1); T(g_stub_this == &pso); T(g_stub_blob == &blob);
        T(blob == (ID3DBlob *)0x1234);                 /* untouched, as before */
        T(g_log_calls == 0);
        hr = pso_GetCachedBlob(&pso, NULL);            /* the stub's own answer, with the same arguments */
        T(hr == E_NOTIMPL); T(g_stub_calls == 2); T(g_stub_blob == NULL);
        T(g_cfg_reads == 1);                            /* read once */
        puts("off: the stub, same arguments, no log, out pointer untouched");
    } else {
        hr = pso_GetCachedBlob(&pso, NULL);
        T(hr == E_POINTER); T(g_stub_calls == 0);
        hr = pso_GetCachedBlob(&pso, &blob);
        T(hr == S_OK); T(g_stub_calls == 0); T(blob && blob != (ID3DBlob *)0x1234);
        T(blob->size == 16); T(!memcmp(blob->data, "MADPSOC1", 8)); { int i; for (i = 8; i < 16; i++) T(blob->data[i] == 0); }
        hr = pso_GetCachedBlob(&pso, &blob);
        T(hr == S_OK);
        T(g_log_calls == 1);                            /* once */
        T(g_cfg_reads == 1);
        puts("on: a 16-byte MADPSOC1 blob, E_POINTER for NULL, the stub never called, logged once");
    }
    return 0;
}
'''
if cc:
    with tempfile.TemporaryDirectory() as tmp:
        c = pathlib.Path(tmp) / "t.c"
        c.write_text(HARNESS)
        exe = pathlib.Path(tmp) / "t"
        r = subprocess.run([cc, "-O1", "-Wall", "-Werror", "-Wno-unused-function", "-o", str(exe), str(c)], capture_output=True, text=True)
        check("the function and its switch compile on the host", r.returncode == 0)
        if r.returncode:
            print(r.stderr[-3000:])
        else:
            for value, label in ((None, "unset"), ("0", "0"), ("", "empty"), ("yes", "yes"), ("1", "1"), ("2", "2")):
                import os
                env = {k: v for k, v in os.environ.items() if k != "PSOBLOB_KEY"}
                if value is not None:
                    env["PSOBLOB_KEY"] = value
                run = subprocess.run([str(exe)], capture_output=True, text=True, env=env)
                print("     [key %s] %s" % (label, run.stdout.strip().splitlines()[-1] if run.stdout.strip() else run.stderr.strip()))
                check("switch %s: %s" % (label, "answers the blob" if value in ("1", "2") else "the stub, as before"), run.returncode == 0)
else:
    print("note: no host C compiler; the function was not run")

sys.exit(0 if ok else 1)
