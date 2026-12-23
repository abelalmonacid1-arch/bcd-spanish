#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Opt-in ID3D12Device1::CreatePipelineLibrary of the D3D12 runtime; no device.

madeira-d3d12/src/pe/madeira_d3d12.c, block "ID3D12PipelineLibrary": with bcd.cfg / game file
d3d12-pipeline-library = 1 the call makes a library that keeps no pipeline (the loads answer
E_INVALIDARG, "the name is not in the library"; StorePipeline accepts and forgets; the serialized
form is 16 bytes), instead of the generated stub's E_NOTIMPL. Returnal (Unreal; Send Log CWKVD7,
build 574) ends in a LowLevelFatalError when the call fails; GTA V Enhanced and RDR2 call it too and
carry on with the failure, so the default stays the stub.

  * cuts the blob helpers (between "piplib-test:begin" and "piplib-test:end"), compiles them on the
    host and runs them: an empty blob and the one Serialize writes are accepted, anything else is
    refused; Serialize writes the 16-byte header and refuses a short buffer.
"""
import pathlib, shutil, subprocess, sys, tempfile

R = pathlib.Path(__file__).resolve().parents[2]
SRC = (R / "madeira-d3d12/src/pe/madeira_d3d12.c").read_text()
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok = ok and bool(cond)


# --- the blob helpers on the host ------------------------------------------
cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
b = SRC.index("/* piplib-test:begin */")
e = SRC.index("/* piplib-test:end */")
HARNESS = r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef long HRESULT; typedef size_t SIZE_T;
#define S_OK ((HRESULT)0)
#define E_INVALIDARG ((HRESULT)0x80070057L)
''' + SRC[b:e] + r'''
#define T(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); return 1; } } while (0)
int main(void) {
    unsigned char buf[32];
    T(MAD_PIPLIB_BLOB_SIZE == 16);
    /* nothing: an empty library */
    T(mad_piplib_blob_ok(NULL, 0)); T(mad_piplib_blob_ok(buf, 0));
    /* what Serialize writes comes back as an empty library */
    memset(buf, 0xAA, sizeof buf);
    T(mad_piplib_serialize(buf, 16) == S_OK);
    T(!memcmp(buf, "MADPLIB1", 8)); { int i; for (i = 8; i < 16; i++) T(buf[i] == 0); } T(buf[16] == 0xAA);
    T(mad_piplib_blob_ok(buf, 16));
    /* a larger buffer is fine; only the header is written */
    memset(buf, 0xAA, sizeof buf); T(mad_piplib_serialize(buf, 32) == S_OK); T(buf[15] == 0 && buf[16] == 0xAA);
    /* not ours */
    T(!mad_piplib_blob_ok(buf, 15)); T(!mad_piplib_blob_ok(buf, 17)); T(!mad_piplib_blob_ok(NULL, 16));
    buf[0] = 'X'; T(!mad_piplib_blob_ok(buf, 16));
    memset(buf, 0, sizeof buf); T(!mad_piplib_blob_ok(buf, 16));
    /* Serialize refuses a short or missing buffer and writes nothing */
    memset(buf, 0xAA, sizeof buf); T(mad_piplib_serialize(buf, 15) == E_INVALIDARG); T(buf[0] == 0xAA);
    T(mad_piplib_serialize(NULL, 16) == E_INVALIDARG); T(mad_piplib_serialize(buf, 0) == E_INVALIDARG);
    puts("helpers: ok");
    return 0;
}
'''
if cc:
    with tempfile.TemporaryDirectory() as tmp:
        c = pathlib.Path(tmp) / "t.c"
        c.write_text(HARNESS)
        exe = pathlib.Path(tmp) / "t"
        r = subprocess.run([cc, "-O1", "-Wall", "-Werror", "-o", str(exe), str(c)], capture_output=True, text=True)
        check("the blob helpers compile on the host", r.returncode == 0)
        if r.returncode:
            print(r.stderr)
        else:
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            print(run.stdout.rstrip())
            check("empty and own blobs accepted, others refused; Serialize writes the 16-byte header", run.returncode == 0)
else:
    check("a host C compiler is available to run the helpers", False)

sys.exit(0 if ok else 1)
