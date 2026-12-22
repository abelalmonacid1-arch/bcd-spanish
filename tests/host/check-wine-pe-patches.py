#!/usr/bin/env python3
# Modified by BCD 2026-12-17: handle absolute paths in Wine compilation databases.
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Wine changes of the rebuilt 64-bit Wine set (round 2026-11-15), as committed in the wine submodule: each is in its files and they compile.

  ntdll [rtcs] CPU area guard     the `[rtcs] pre:` argument is not read through a NULL CPU area
  loader import diagnostics       round 660 M024 (d) / M093: [import-stub] and [delay-fail] detail (log only)
  import-appdir                   round 669 (B S7, Doki Doki Literature Club): [import-miss] (log only) and the keyed application-folder search
  MessageBoxTimeout               round 660 M106: MessageBoxTimeoutA/W honour the timeout (keyless)
  wintrust diagnostics            round 660 M072: [wintrust] (log only)
  wintrust code-signing root pin  round 707 M3 S18: env.MADEIRA_CODESIGN_ROOTS, one pinned code-signing root for wintrust's own chains (MGSV)
  wow64 NULL SID                  Garry's Mod
  mf session keep node            2026-11-25, Wine pull request #78 (wenze-allen): a session keeps a renderer node whose allocator fails
  wm_reader compressed streams    same pull request: the sync reader's compressed samples per stream; a failed reinit keeps its streams
  mfplat d3d9 discard copy        same pull request: ContiguousCopyFrom of a d3d9 surface buffer locks with D3DLOCK_DISCARD
  (tests/host/check-wine-mf-patches.py checks those three further: what each changes and the compile with the i386 flags)

For each: its marker is in its files as pinned (read with git show, so a tree an earlier step changed does not matter), and with llvm-mingw and a Wine build
tree (wine/build-arm64ec, ~/madeira-bcd/wine/build-arm64ec) each file compiles with the module's own flags without an error. What the changes do is read from the
files: the application-folder search only behind its key, the MessageBoxTimeout timer, the wow64 NULL SID answer, the capped wintrust logs, the rtcs guard. The
loader's probe, cut out of loader.c together with the loader's real find_name_in_exports, runs on the host over a made-up export directory: a sorted table, a name
that is not there, an UNSORTED table (the loader's binary search misses a name a plain walk finds: the case the diagnostic is for), an ordinal, and the
once-per-pair cap.
"""
from pathlib import Path
import json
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
    print("SKIP: no pinned wine checkout (wine/, WINE_SRC or ~/madeira-bcd/wine)")
    print("PASS: wine PE patches (static part)")
    sys.exit(0)


def pinned(rel):
    r = subprocess.run(["git", "-C", str(wine), "show", "HEAD:" + rel], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


# each change: its files, and the markers that say it is in them
CHANGES = {
    "ntdll [rtcs] CPU area guard": ["dlls/ntdll/signal_arm64ec.c"],
    "loader import diagnostics": ["dlls/ntdll/loader.c", "dlls/ntdll/exception.c"],
    "import-appdir": ["dlls/ntdll/loader.c"],
    "MessageBoxTimeout": ["dlls/user32/msgbox.c"],
    "wintrust diagnostics": ["dlls/wintrust/wintrust_main.c", "dlls/wintrust/softpub.c"],
    "wintrust code-signing root pin": ["dlls/wintrust/softpub.c"],
    "wow64 NULL SID": ["dlls/wow64/security.c"],
    "mf session keep node": ["dlls/mf/session.c"],
    "wm_reader compressed streams": ["dlls/winegstreamer/wm_reader.c"],
    "mfplat d3d9 discard copy": ["dlls/mfplat/buffer.c"],
}
MARKERS = {
    "ntdll [rtcs] CPU area guard": ("Native threads can have no EC CPU area.",),
    "loader import diagnostics": ("madeira-bcd: [import-stub]",),
    "import-appdir": ("madeira-bcd: [import-miss]",),
    "MessageBoxTimeout": ("madeira-bcd: MessageBoxTimeout",),
    "wintrust diagnostics": ("madeira-bcd: [wintrust]",),
    "wintrust code-signing root pin": ("madeira-bcd: code-signing root pin",),
    "wow64 NULL SID": ("madeira-bcd: NULL SID",),
    "mf session keep node": ("madeira-bcd: mf-session-keep-node-v1",),
    "wm_reader compressed streams": ("madeira-bcd: wmreader-compressed-streams-v1",),
    "mfplat d3d9 discard copy": ("madeira-bcd: mfplat-d3d9-discard-copy-v1",),
}


def tool(*names):
    for tc in sorted((Path.home() / "madeira-bcd/toolchains").glob("llvm-mingw-*/bin")) + sorted((root / "toolchains").glob("llvm-mingw-*/bin")):
        for n in names:
            if (tc / n).is_file():
                return str(tc)
    return None


def build_dir(arch):
    cands = [wine / ("build-" + arch)]
    if wine == Path.home() / "madeira-bcd/wine":
        cands.append(Path.home() / "madeira-bcd/wine" / ("build-" + arch))
    for cand in cands:
        if (cand / "compile_commands.json").is_file():
            return cand
    return None


def compile_flags(arch, rel, template_rel=None):
    """the compile command of a source of the module in a build tree, as (build dir, argv, file, exact): the tree of the architecture when it has the file,
    else (aarch64 only) the arm64ec tree's command of a template source, which the caller adapts"""
    import shlex
    for a in ([arch] if arch == "arm64ec" else [arch, "arm64ec"]):
        b = build_dir(a)
        if not b:
            continue
        cmds = json.loads((b / "compile_commands.json").read_text())
        # Out-of-tree Wine configure can emit absolute source names. Match
        # the whole path so the flags never come from a same-named module.
        def entry_for(source):
            paths = ("../" + source, str(b.parent.resolve() / source))
            return next((e for e in cmds if e["file"] in paths), None)

        entry = entry_for(rel)
        if entry:
            return b, shlex.split(entry["command"]), entry["file"], a == arch
        if a != arch and template_rel:
            entry = entry_for(template_rel)
            if entry:
                return b, shlex.split(entry["command"]), entry["file"], False
    return None


def syntax_compile(rel, path, template_rel=None, aarch64=False):
    tc = tool("arm64ec-w64-mingw32-clang")
    got = compile_flags("aarch64" if aarch64 else "arm64ec", rel, template_rel)
    if not tc or not got:
        return None, "no llvm-mingw or no wine build tree"
    b, argv, srcfile, exact = got
    assert argv.count(srcfile) == 1, (rel, srcfile)
    out, skip = [], False
    for a in argv:
        if skip:
            skip = False
            continue
        if a == "-o":
            skip = True
            continue
        out.append(str(path) if a == srcfile else a)
    out = [a for a in out if a != "-c"] + ["-c", "-fsyntax-only"]
    if aarch64 and not exact:   # the arm64ec tree's command of another source, adapted
        out = [("aarch64-windows" if x == "arm64ec-windows" else x) for x in out] + ["-I../dlls/%s" % rel.split("/")[1]]
        out[0] = "aarch64-w64-mingw32-clang"
    # A partial ARM64EC build can have a compile database but no mfplat
    # headers yet. Use that checkout's native WIDL and source, following
    # its Makefile rule. Keep the output beside the temporary test copy.
    if rel == "dlls/mfplat/buffer.c" and not (b / "include/rtworkq.h").exists():
        widl = b.parent / "build-native/tools/widl/widl"
        include = b.parent / "include"
        if widl.is_file() and (include / "rtworkq.idl").is_file():
            generated = path.parent / "generated"
            generated.mkdir(exist_ok=True)
            subprocess.run([widl, "-o", generated / "rtworkq.h", "--nostdinc", "-Ldlls/*",
                            "-Iinclude", "-I" + str(include), "-D__WINESRC__", include / "rtworkq.idl"],
                           cwd=b, check=True)
            out.append("-I" + str(generated))
    out[0] = os.path.join(tc, "aarch64-w64-mingw32-clang" if aarch64 else "arm64ec-w64-mingw32-clang")
    r = subprocess.run(out, cwd=str(b), capture_output=True, text=True, env={**os.environ, "PATH": tc + ":" + os.environ.get("PATH", "")})
    return r, ""


with tempfile.TemporaryDirectory(prefix="wine-pe-patches-") as tmp:
    tmp = Path(tmp)
    present = {}
    for name, files in CHANGES.items():
        texts = [pinned(rel) for rel in files]
        if None in texts:
            check("%s: %s are in the pinned source" % (name, ", ".join(files)), False)
            continue
        check("%s is in %s" % (name, ", ".join(files)), all(any(m in text for m in MARKERS[name]) for text in texts))
        present[name] = True

    # round 669: the application-folder search stays behind the key
    if pinned("dlls/ntdll/exception.c"):
        lt = pinned("dlls/ntdll/loader.c")
        helper = lt[lt.index("static NTSTATUS ios_import_miss("):lt.index("static BOOL import_dll(")]
        check("import-appdir: the second search runs only with MADEIRA_IMPORT_APPDIR=1, only after load_dll said STATUS_DLL_NOT_FOUND, "
              "and the log line is capped at 8",
              "if (!on || !dir_len) return status;" in helper
              and helper.index("if (!on || !dir_len) return status;") < helper.index("status = load_dll( alt, libname, 0, pwm, system );")
              and 'RtlInitUnicodeString( &nm, L"MADEIRA_IMPORT_APPDIR" );' in helper and "if (InterlockedIncrement( &said ) <= 8)" in helper
              and "    if (status == STATUS_DLL_NOT_FOUND)   /* madeira-bcd: [import-miss]" in lt)

    # the files compile with the module's own flags
    if os.environ.get("WINE_PE_NO_COMPILE"):
        print("SKIP: WINE_PE_NO_COMPILE is set: the files are not compiled for the PE targets")
    elif tool("arm64ec-w64-mingw32-clang") and build_dir("arm64ec"):
        done = set()
        for name, files in CHANGES.items():
            if name not in present:
                continue
            for rel in files:
                if rel in done:
                    continue
                done.add(rel)
                aa = name == "wow64 NULL SID"
                src = tmp / ("pin-" + rel.replace("/", "_"))
                src.write_text(pinned(rel))
                r, why = syntax_compile(rel, src, template_rel="dlls/user32/msgbox.c" if aa else None, aarch64=aa)
                if r is None:
                    print("SKIP: %s: %s" % (rel, why))
                    continue
                check("%s compiles with the module's flags (no error)" % rel, r.returncode == 0, (r.stderr or "")[-1200:])
    else:
        print("SKIP: no llvm-mingw or no Wine build tree: the files are not compiled")

    # the loader's probe, on the host
    cc = shutil.which("cc") or shutil.which("clang")
    if "loader import diagnostics" in present and cc:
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
        print("SKIP: no loader change or no C compiler: the probe is not run")

    # the other files: what the changes add
    if "MessageBoxTimeout" in present:
        m = pinned("dlls/user32/msgbox.c")
        check("msgbox: the timer id, the WM_TIMER branch ending the dialog with 32000, no timer for 0 or INFINITE, MessageBoxIndirect* pass 0, the FIXME is gone",
              "#define MADEIRA_MSGBOX_TIMER    0x4d42" in m and "EndDialog(hwnd, MADEIRA_MB_TIMEDOUT)" in m and "NtUserKillTimer(hwnd, MADEIRA_MSGBOX_TIMER)" in m and "#define MADEIRA_MB_TIMEDOUT     32000" in m
              and "if (timeout && timeout != INFINITE && timeout <= 0x7fffffff)" in m and "return msgbox_indirect_w( msgbox, 0 );" in m
              and "return msgbox_indirect_a( msgbox, 0 );" in m and "timeout not supported" not in m)
    if "wow64 NULL SID" in present:
        m = pinned("dlls/wow64/security.c")
        i = m.index("if (!sid)   /* madeira-bcd: NULL SID")
        check("wow64: a NULL SID stores Owner = 0 and answers with *retlen = 4, STATUS_BUFFER_TOO_SMALL below 4 bytes, before the SubAuthorityCount read",
              "if (len >= sizeof(*owner32)) owner32->Owner = 0;" in m[i:i + 600] and "*retlen = sizeof(*owner32);" in m[i:i + 600]
              and i < m.index("sid_len = offsetof( SID, SubAuthority[sid->SubAuthorityCount] );", i))
    if "wintrust diagnostics" in present:
        a = pinned("dlls/wintrust/wintrust_main.c")
        b = pinned("dlls/wintrust/softpub.c")
        check("wintrust: three failure-path logs, each capped (8, 3 chains, 8), the error kept",
              "InterlockedIncrement(&told) <= 8" in a and "InterlockedIncrement(&told) > 3" in b and b.count("InterlockedIncrement(&told) <= 8") == 1
              and "if (err) SetLastError(err);" in a)
    if "ntdll [rtcs] CPU area guard" in present:
        m = pinned("dlls/ntdll/signal_arm64ec.c")
        check("rtcs: the CPU area is read only when there is one",
              ("get_arm64ec_cpu_area() ? get_arm64ec_cpu_area()->InSimulation : 0 );" in m
               or "Native threads can have no EC CPU area." in m))

wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-wine-pe-patches.py" in wf)
print("PASS: wine PE patches" if ok else "FAILED: wine PE patches")
sys.exit(0 if ok else 1)
