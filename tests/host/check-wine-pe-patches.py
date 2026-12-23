#!/usr/bin/env python3
# Modified by BCD 2026-12-17: handle absolute paths in Wine compilation databases.
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Wine loader's import diagnostics, [import-stub] and [delay-fail] detail (log only), as committed in the wine submodule.

The loader's probe, cut out of loader.c (read with git show) together with the loader's real find_name_in_exports, runs on the host over a made-up export
directory: a sorted table, a name that is not there, an UNSORTED table (the loader's binary search misses a name a plain walk finds: the case the diagnostic is
for), an ordinal, and the once-per-pair cap.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1800]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wine = None
for cand in (root / "wine", Path(os.environ.get("WINE_SRC", "/nonexistent")), Path.home() / "madeira-bcd/wine"):
    if (cand / "dlls/ntdll/loader.c").is_file() and (cand / ".git").exists():
        wine = cand
        break
if not wine:
    print("FAILED: no pinned wine checkout (wine/, WINE_SRC or ~/madeira-bcd/wine)")
    sys.exit(1)


def pinned(rel):
    r = subprocess.run(["git", "-C", str(wine), "show", "HEAD:" + rel], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


with tempfile.TemporaryDirectory(prefix="wine-pe-patches-") as tmp:
    tmp = Path(tmp)
    # the loader's probe, on the host
    cc = shutil.which("cc") or shutil.which("clang")
    if cc:
        text = pinned("dlls/ntdll/loader.c")
        fn = re.search(r"static int find_name_in_exports\(.*?\n}\n", text, re.S).group(0)
        probe = text[text.index("static void ios_import_probe("):text.index("/* the module that called a stub")]
        harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <stdint.h>
typedef uint32_t DWORD; typedef uint16_t WORD; typedef uint32_t ULONG; typedef void *HMODULE; typedef unsigned int UINT;
typedef struct { DWORD Characteristics, TimeDateStamp; WORD MajorVersion, MinorVersion; DWORD Name, Base, NumberOfFunctions, NumberOfNames,
                 AddressOfFunctions, AddressOfNames, AddressOfNameOrdinals; } IMAGE_EXPORT_DIRECTORY;
typedef struct { struct { WORD Machine; } FileHeader; } IMAGE_NT_HEADERS;
typedef struct { uint16_t *Buffer; } USTR;
typedef struct { struct { void *DllBase; DWORD SizeOfImage; USTR FullDllName, BaseDllName; } ldr; } WINE_MODREF;
#define IMAGE_DIRECTORY_ENTRY_EXPORT 0
#define TRUE 1
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define __TRY {
#define __EXCEPT_PAGE_FAULT } if (0) {
#define __ENDTRY }
static const char *debugstr_a(const char *s) { static char b[8][200]; static int i; i = (i + 1) % 8; if (!s) return "(null)"; snprintf(b[i], 200, "\"%s\"", s); return b[i]; }
static const char *debugstr_w(const uint16_t *s) { static char b[8][200]; static int i; char *o; i = (i + 1) % 8; o = b[i]; *o++ = 'L'; *o++ = '"'; while (s && *s) *o++ = (char)*s++; *o++ = '"'; *o = 0; return b[i]; }
static const char *wine_dbg_sprintf(const char *fmt, ...) { static char b[8][300]; static int i; va_list ap; i = (i + 1) % 8; va_start(ap, fmt); vsnprintf(b[i], 300, fmt, ap); va_end(ap); return b[i]; }
static void err_out(const char *fmt, ...)
{
    char f[1024]; char *o = f; const char *p = fmt; va_list ap;
    while (*p && o < f + sizeof(f) - 8) { if (!strncmp(p, "%p", 2)) { memcpy(o, "0x%x", 4); o += 4; p += 2; } else *o++ = *p++; }
    *o = 0; va_start(ap, fmt); vprintf(f, ap); va_end(ap);
}
#define ERR(...) err_out(__VA_ARGS__)
static unsigned char image[0x4000];
static IMAGE_NT_HEADERS nt = { { 0xaa64 } };
static int have_exports = 1;
static void *get_rva(HMODULE module, DWORD va) { return (char *)module + va; }
static IMAGE_NT_HEADERS *RtlImageNtHeader(HMODULE m) { return &nt; }
static void *RtlImageDirectoryEntryToData(HMODULE m, int mapped, int dir, DWORD *size)
{
    *size = have_exports ? 0x200 : 0;
    return have_exports ? image + 0x100 : NULL;
}
@FIND@
@PROBE@
static void setup(const char **names, int n, int sorted, DWORD base)
{
    IMAGE_EXPORT_DIRECTORY *e = (IMAGE_EXPORT_DIRECTORY *)(image + 0x100);
    DWORD *nm = (DWORD *)(image + 0x400), *fn = (DWORD *)(image + 0x800); WORD *ord = (WORD *)(image + 0xc00);
    int i;
    memset(image, 0, sizeof(image));
    e->Base = base; e->NumberOfFunctions = n; e->NumberOfNames = n;
    e->AddressOfNames = 0x400; e->AddressOfFunctions = 0x800; e->AddressOfNameOrdinals = 0xc00;
    for (i = 0; i < n; i++)
    {
        strcpy((char *)image + 0x1000 + 0x40 * i, names[i]);
        nm[i] = 0x1000 + 0x40 * i; ord[i] = i; fn[i] = 0x2000 + 0x10 * i;
    }
    (void)sorted;
}
int main(int argc, char **argv)
{
    int mode = atoi(argv[1]);
    uint16_t imp_name[] = { 'g','a','m','e','.','e','x','e', 0 }, exp_name[] = { 's','t','e','a','m','_','a','p','i','6','4','.','d','l','l', 0 };
    WINE_MODREF imp, exp;
    memset(&imp, 0, sizeof(imp)); memset(&exp, 0, sizeof(exp));
    imp.ldr.DllBase = (void *)0x1000; imp.ldr.BaseDllName.Buffer = imp_name; imp.ldr.FullDllName.Buffer = imp_name;
    exp.ldr.DllBase = image; exp.ldr.SizeOfImage = 0x4000; exp.ldr.FullDllName.Buffer = exp_name; exp.ldr.BaseDllName.Buffer = exp_name;
    static const char *sorted_names[] = { "SteamAPI_GetHSteamPipe", "SteamAPI_Init", "SteamAPI_RunCallbacks", "SteamAPI_Shutdown" };
    static const char *unsorted_names[] = { "SteamAPI_RunCallbacks", "SteamAPI_Shutdown", "SteamAPI_GetHSteamPipe", "SteamAPI_Init" };   /* the loader probes 1, then 0: Init is at 3 */
    switch (mode)
    {
    case 0: setup(sorted_names, 4, 1, 1); ios_import_probe("[import-stub]", "x", &imp, &exp, "SteamAPI_Init", 0); break;
    case 1: setup(sorted_names, 4, 1, 1); ios_import_probe("[import-stub]", "x", &imp, &exp, "SteamAPI_IsSteamRunning", 0); break;
    case 2: setup(unsorted_names, 4, 0, 1); ios_import_probe("[import-stub]", "x", &imp, &exp, "SteamAPI_Init", 0); break;
    case 3: setup(sorted_names, 4, 1, 1); ios_import_probe("[import-stub]", "x", &imp, &exp, NULL, 3); break;
    case 4: setup(sorted_names, 4, 1, 1); ios_import_probe("[import-stub]", "x", &imp, &exp, NULL, 9); break;
    case 5: have_exports = 0; setup(sorted_names, 4, 1, 1); ios_import_probe("[delay-fail]", "x", &imp, &exp, "SteamAPI_Init", 0); break;
    case 6:   /* once per (importer, exporter): the second import of one pair prints nothing; nine pairs print eight */
        { WINE_MODREF e2[9]; int i; setup(sorted_names, 4, 1, 1);
          ios_import_stub_diag(&imp, &exp, "steam_api64.dll", "SteamAPI_Init", 0);
          ios_import_stub_diag(&imp, &exp, "steam_api64.dll", "SteamAPI_Other", 0);
          for (i = 0; i < 9; i++) { e2[i] = exp; ios_import_stub_diag(&imp, &e2[i], "d.dll", "N", 0); } }
        break;
    }
    return 0;
}
'''.replace("@FIND@", fn).replace("@PROBE@", probe)   # probe holds ios_import_probe and ios_import_stub_diag
        (tmp / "h.c").write_text(harness)
        c = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wno-unused-function", "-Wno-format", "-Wno-unused-variable", "-o", str(tmp / "h"), str(tmp / "h.c")],
                           capture_output=True, text=True)
        check("the loader's probe and the pair-once function, with the loader's real find_name_in_exports, compile on the host", c.returncode == 0, c.stderr[-1500:])
        if c.returncode == 0:
            def run(mode):
                return subprocess.run([str(tmp / "h"), str(mode)], capture_output=True, text=True).stdout.splitlines()
            o = run(0)
            check("a name in a sorted table: bsearch and walk agree, the neighbours are named",
                  len(o) == 1 and "bsearch=1 walk=1 rva=0x2010" in o[0] and 'nearest: "SteamAPI_GetHSteamPipe" .. "SteamAPI_RunCallbacks"' in o[0]
                  and "names=4 funcs=4 base-ordinal=1" in o[0] and "machine=0xaa64" in o[0], o)
            o = run(1)
            check("a name that is not in the table: bsearch=-1 walk=-1, rva 0, the names on either side", len(o) == 1 and "bsearch=-1 walk=-1 rva=0 " in o[0]
                  and 'nearest: "SteamAPI_Init" .. "SteamAPI_RunCallbacks"' in o[0], o)
            o = run(2)
            check("an UNSORTED table: the loader's binary search misses a name that a plain walk finds (bsearch=-1, walk=3)", len(o) == 1 and "walk=3 " in o[0]
                  and "bsearch=-1" in o[0] and "rva=0x2030" in o[0], o)
            o = run(3)
            check("an ordinal in range: its RVA, no name", len(o) == 1 and "rva=0x2020" in o[0] and "bsearch=-1 walk=-1" in o[0], o)
            o = run(4)
            check("an ordinal out of range: rva 0", len(o) == 1 and "rva=0 " in o[0], o)
            o = run(5)
            check("a module without an export directory: export-dir=0 names=0 funcs=0", len(o) == 1 and "export-dir=0 names=0 funcs=0" in o[0], o)
            o = run(6)
            check("one line per (importer, exporter) pair, eight pairs at most", len(o) == 8 and all(l.startswith("[import-stub]") for l in o), o)
    else:
        check("a C compiler is found to run the loader's probe", False)

print("PASS: wine PE patches" if ok else "FAILED: wine PE patches")
sys.exit(0 if ok else 1)
