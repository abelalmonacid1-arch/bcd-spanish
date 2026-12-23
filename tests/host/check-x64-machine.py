#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_X64_MACHINE = 1: a 32-bit program hears AMD64 as the native machine
(BeamNG.drive's launcher started its native ARM64 build, BinArm64\\BeamNG.drive.arm64.exe, which cannot load: SYDJDY,
DZ6BN4, VV1FQ4, PEVMEQ).
"""
from pathlib import Path
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, extra=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + ((" :: " + str(extra)) if (extra and not cond) else ""))
    ok &= bool(cond)


def wine_tree():
    for c in (os.environ.get("BCD_WINE_SRC"), root / "wine", Path.home() / "madeira-bcd/wine"):
        if c and (Path(c) / "dlls/kernelbase/process.c").is_file():
            return Path(c)
    return None


def between(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i) + len(end)]


KB_STUBS = r'''
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
typedef int BOOL; typedef unsigned short USHORT; typedef unsigned int DWORD; typedef int LONG; typedef void *HANDLE;
typedef unsigned short WCHAR; typedef unsigned int NTSTATUS;
#define WINAPI
#define DECLSPEC_HOTPATCH
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define IMAGE_FILE_MACHINE_I386 0x014c
#define IMAGE_FILE_MACHINE_AMD64 0x8664
#define IMAGE_FILE_MACHINE_ARM64 0xaa64
static int err_calls;
#define ERR(...) (err_calls++)
static WCHAR g_value[16]; static int g_set;
static DWORD GetEnvironmentVariableW( const WCHAR *name, WCHAR *buf, DWORD size )
{
    DWORD len = 0;
    if (!g_set) return 0;
    while (g_value[len]) len++;
    if (len + 1 > size) return len + 1;
    memcpy( buf, g_value, (len + 1) * sizeof(WCHAR) );
    return len;
}
static LONG InterlockedIncrement( LONG volatile *p ) { return ++*p; }
static USHORT g_host_native, g_host_process; static NTSTATUS g_status;
static NTSTATUS RtlWow64GetProcessMachines( HANDLE process, USHORT *machine, USHORT *native )
{
    if (g_status) return g_status;
    if (machine) *machine = g_host_process;
    if (native) *native = g_host_native;
    return 0;
}
static BOOL set_ntstatus( NTSTATUS status ) { return !status; }
'''
KB_EXPORTS = r'''
void set_key( const char *v ) { int i = 0; g_set = v != NULL; if (v) { for (; v[i]; i++) g_value[i] = (WCHAR)v[i]; g_value[i] = 0; } }
int call( unsigned host_native, unsigned host_process, unsigned status, int null_native, unsigned *out )
{
    USHORT machine = 0x1111, native = 0x2222;
    BOOL ret;
    g_host_native = host_native; g_host_process = host_process; g_status = status;
    ret = IsWow64Process2( (HANDLE)0x10, &machine, null_native ? NULL : &native );
    out[0] = machine; out[1] = null_native ? 0x2222 : native;
    return ret;
}
int err_count( void ) { return err_calls; }
'''
ENV_STUBS = r'''
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
typedef int BOOL; typedef unsigned short USHORT; typedef unsigned short WCHAR; typedef unsigned int NTSTATUS;
typedef struct { USHORT Length, MaximumLength; WCHAR *Buffer; } UNICODE_STRING;
#define RTL_CONSTANT_STRING(s) { sizeof(s) - sizeof(WCHAR), sizeof(s), (WCHAR *)(s) }
static NTSTATUS RtlQueryEnvironmentVariable_U( WCHAR *env, UNICODE_STRING *name, UNICODE_STRING *value )
{
    unsigned n = name->Length / sizeof(WCHAR);
    for (; *env; env += wcslen16( env ) + 1)
    {
        unsigned i;
        for (i = 0; i < n && env[i] && (env[i] | 0x20) == (name->Buffer[i] | 0x20); i++) ;
        if (i == n && env[n] == '=')
        {
            unsigned len = wcslen16( env + n + 1 );
            if ((len + 1) * sizeof(WCHAR) > value->MaximumLength) { value->Length = len * sizeof(WCHAR); return 0xC0000023; }
            memcpy( value->Buffer, env + n + 1, (len + 1) * sizeof(WCHAR) );
            value->Length = len * sizeof(WCHAR);
            return 0;
        }
    }
    return 0xC0000100;
}
'''
ENV_PRE = "static unsigned wcslen16( const unsigned short *s ) { unsigned n = 0; while (s[n]) n++; return n; }\n"
ENV_EXPORTS = r'''
int wanted( WCHAR *env ) { return madeira_x64_machine( env ); }
'''


def fork_run(fn):
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r)
        try:
            out = json.dumps(fn())
        except BaseException as e:      # noqa
            out = json.dumps({"error": repr(e)})
        os.write(w, out.encode())
        os._exit(0)
    os.close(w)
    data = b""
    while True:
        chunk = os.read(r, 65536)
        if not chunk:
            break
        data += chunk
    os.close(r)
    os.waitpid(pid, 0)
    return json.loads(data.decode()) if data else {"error": "no answer (child died)"}


wine = wine_tree()
if wine is None or not shutil.which("cc"):
    print("SKIP: no Wine source tree or no C compiler (set BCD_WINE_SRC)")
else:
    texts = {name: (wine / name).read_text() for name in ("dlls/kernelbase/process.c", "dlls/ntdll/env.c")}

    # behaviour of the functions
    kb = texts["dlls/kernelbase/process.c"]
    kb_snip = between(kb, "static BOOL madeira_x64_machine(void)", "    return ret;\n}\n")
    env = texts["dlls/ntdll/env.c"]
    env_snip = between(env, "static BOOL madeira_x64_machine( WCHAR *env )", "buf[0] == '1';\n}\n")
    ext = ".dylib" if sys.platform == "darwin" else ".so"
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        (t / "kb.c").write_text(KB_STUBS + kb_snip + KB_EXPORTS)
        (t / "env.c").write_text(ENV_STUBS.replace("static NTSTATUS RtlQueryEnvironmentVariable_U",
                                                    ENV_PRE + "static NTSTATUS RtlQueryEnvironmentVariable_U", 1)
                                 + env_snip + ENV_EXPORTS)
        libs = {}
        for tag in ("kb", "env"):
            r = subprocess.run(["cc", "-shared", "-fPIC", "-fshort-wchar", "-w", "-O0", str(t / (tag + ".c")), "-o",
                                str(t / (tag + ext))], capture_output=True, text=True)
            check("the extracted " + tag + " functions compile on the host", r.returncode == 0, r.stderr[-1500:])
            if r.returncode == 0:
                libs[tag] = str(t / (tag + ext))
        if "kb" in libs:
            ARM, AMD, I386 = 0xAA64, 0x8664, 0x14C

            def scenario(key, native=ARM, process=I386, status=0, null_native=False, calls=1):
                def run():
                    lib = ctypes.CDLL(libs["kb"])
                    lib.set_key.argtypes = [ctypes.c_char_p]
                    lib.call.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_int,
                                         ctypes.POINTER(ctypes.c_uint * 2)]
                    lib.set_key(key.encode() if key is not None else None)
                    out = (ctypes.c_uint * 2)()
                    ret = None
                    for _ in range(calls):
                        ret = lib.call(native, process, status, int(null_native), ctypes.byref(out))
                    return {"ret": ret, "machine": out[0], "native": out[1], "errs": lib.err_count()}
                return fork_run(run)

            r = scenario(None)
            check("variable unset: IsWow64Process2 still says native ARM64 (process machine i386)",
                  r == {"ret": 1, "machine": I386, "native": ARM, "errs": 0}, r)
            for key in ("0", "11", "", "yes", "true"):
                r = scenario(key)
                check("variable = %r: unchanged" % key, r["native"] == ARM and r["errs"] == 0, r)
            r = scenario("1")
            check("variable = 1: native ARM64 is reported as AMD64, the process machine stays i386",
                  r == {"ret": 1, "machine": I386, "native": AMD, "errs": 1}, r)
            r = scenario("1", calls=10)
            check("the log line is limited to 4", r["errs"] == 4 and r["native"] == AMD, r)
            for native in (AMD, I386):
                r = scenario("1", native=native)
                check("variable = 1 and native %#x: unchanged" % native, r["native"] == native and r["errs"] == 0, r)
            r = scenario("1", status=0xC0000005)
            check("a failing query is passed on as it was (FALSE, outputs not rewritten)",
                  r["ret"] == 0 and r["native"] == 0x2222 and r["errs"] == 0, r)
            r = scenario("1", null_native=True)
            check("a NULL native-machine pointer is left alone", r["ret"] == 1 and r["errs"] == 0, r)
        if "env" in libs:
            def wanted(block):
                def run():
                    lib = ctypes.CDLL(libs["env"])
                    data = ("\0".join(block) + "\0\0").encode("utf-16-le")
                    buf = ctypes.create_string_buffer(data, len(data))
                    lib.wanted.argtypes = [ctypes.c_void_p]
                    return lib.wanted(ctypes.addressof(buf))
                return fork_run(run)
            check("ntdll helper: MADEIRA_X64_MACHINE=1 in the block it is given is wanted",
                  wanted(["PATH=C:\\x", "MADEIRA_X64_MACHINE=1", "A=B"]) == 1)
            for block in (["PATH=C:\\x"], ["MADEIRA_X64_MACHINE=0"], ["MADEIRA_X64_MACHINE=11"], ["MADEIRA_X64_MACHINE="],
                          ["MADEIRA_X64_MACHINE2=1"]):
                check("ntdll helper: %r is not wanted" % block[0], wanted(block) == 0)

sys.exit(0 if ok else 1)
