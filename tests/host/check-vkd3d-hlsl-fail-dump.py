#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Wine's HLSL compiler (libs/vkd3d/libs/vkd3d-utils/vkd3d_utils_main.c) dumps the shader it refused, on request (night round 2026-11-11, G11 S3).

S.T.A.L.K.E.R. (xrEngine compiles ~100 Direct3D 9 shaders at run time) stops at the first shader vkd3d refuses and the log carries only its first
error, so each device round finds one more wall. With env.MADEIRA_HLSL_FAIL_DUMP = 1 a failed compile writes the compiler's text and the
preprocessed source with the numbers the error lines cite. Checks:
  - the build's checks run this check; the key is in the settings catalog (default off);
  - with a Wine tree (wine/ of this tree, WINE_SRC or ~/madeira-bcd/wine; skipped without one): the dump runs only for a failed
    compile (`ret < 0`) and only through the helper that reads the key;
  - the compiler itself (the Mac: a C compiler, flex, and the parser files of the full tree's i386 build): vkd3d-shader is built on the host
    and the real helper, extracted from vkd3d_utils_main.c, is called after a failing compile exactly as D3DCompile2VKD3D calls it: with the key
    unset nothing is printed; with it set a failing shader prints its header, the compiler's text and the preprocessed lines, and the line the
    error cites holds the offending name (macros expanded); a shader that compiles prints nothing; a process dumps 3 failures at most; a
    1000-line shader stops at 800 lines with a note; a line of 700 characters is cut at 600; the ps_1_x texld fallback of the same file
    retries as ps_2_0 with the same bytecode and leaves other shaders alone; with bison, the parser built from hlsl.y keeps the pixel binding
    of cross-stage register attributes and still reports two active ones; SM4 half add and multiply (hlsl_codegen.c handles
    HLSL_TYPE_HALF) give the same DXBC as float;
  - with the llvm-mingw toolchain and the full tree's i386 build (the Mac): vkd3d_utils_main.c compiles for the i386 farm with the build's flags,
    with no error and no warning.
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os, re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


FILE = "libs/vkd3d/libs/vkd3d-utils/vkd3d_utils_main.c"
MARKER = "madeira-bcd: hlsl fail dump"
SM1_MARKER = "madeira-bcd: hlsl sm1 texld fallback"
ANCHOR = "HRESULT WINAPI D3DCompile2VKD3D(const void *data, SIZE_T data_size, const char *filename,\n"
CALL_NEW = ("    ret = vkd3d_shader_compile(&compile_info, &byte_code, &messages);\n"
            "    if (ret < 0) /* " + MARKER + " */\n"
            "        madeira_hlsl_fail_dump(&compile_info, &preprocess_info, profile, entry_point, flags, messages);\n")
HALF_FILE = "libs/vkd3d/libs/vkd3d-shader/hlsl_codegen.c"

wf = (root / "build/obj/build-definition.txt").read_text()
check("the build's checks run this check", "python3 tests/host/check-vkd3d-hlsl-fail-dump.py" in wf)
cat = (root / "build/tools/gen-config-catalog.py").read_text()
check("the key is in the settings catalog (default off)",
      '"env.MADEIRA_HLSL_FAIL_DUMP"' in cat and 'MADEIRA_HLSL_FAIL_DUMP' in cat[cat.index('"env.MADEIRA_HLSL_FAIL_DUMP"'):][:900]
      and '"default": "0"' in cat[cat.index('"env.MADEIRA_HLSL_FAIL_DUMP"'):][:900])

cands = [root / "wine", Path(os.environ["WINE_SRC"]) if os.environ.get("WINE_SRC") else None, Path.home() / "madeira-bcd/wine"]
wine = next((c for c in cands if c and (c / FILE).is_file()), None)
if not wine:
    print("skip: no Wine tree here (wine/, WINE_SRC or ~/madeira-bcd/wine); the CI and the Mac run the source part")
    print("PASS: a refused shader can be dumped" if ok else "FAILED: vkd3d hlsl fail dump")
    sys.exit(0 if ok else 1)

utils_src = (wine / FILE).read_text()
sm1_start = utils_src.index("/* " + SM1_MARKER + " (")
SM1_HELPER = utils_src[sm1_start:utils_src.index(ANCHOR, sm1_start)]
with tempfile.TemporaryDirectory(prefix="madeira-vkd3d-hlslfail-") as tmp:
    tmp = Path(tmp)
    body = utils_src[utils_src.index("static void madeira_hlsl_fail_dump("):]
    helper = body[:body.index("\n}\n") + 3]
    check("the dump runs only for a failed compile (ret < 0), right after vkd3d_shader_compile, before the messages are handed on",
          CALL_NEW in utils_src and utils_src.index(CALL_NEW) < utils_src.index("if (messages && messages_blob)", utils_src.index(CALL_NEW)))
    check("the helper reads the key once and returns before any work when it is off",
          helper.count('getenv("MADEIRA_HLSL_FAIL_DUMP")') == 1 and helper.index("if (!enabled ||") < helper.index("vkd3d_shader_preprocess("))

    flex = shutil.which("flex")
    cc = shutil.which("cc") or shutil.which("clang")
    bison = next((str(p) for p in (Path('/opt/homebrew/opt/bison/bin/bison'), Path('/usr/local/opt/bison/bin/bison'))
                  if p.is_file()), shutil.which('bison'))
    gen_src = wine / "build-i386/libs/vkd3d/libs/vkd3d-shader"
    need = ["hlsl.tab.c", "hlsl.tab.h", "preproc.tab.c", "preproc.tab.h", "preproc.yy.c"]
    lex = (wine / "libs/vkd3d/libs/vkd3d-shader/hlsl.l").read_text()
    if not flex:
        print("skip: no flex here")
    elif not cc or not all((gen_src / n).is_file() for n in need):
        print("skip: the compiler checks need a C compiler and the parser files of the full tree's i386 build "
              "(wine/build-i386/libs/vkd3d/libs/vkd3d-shader)")
    else:
        (tmp / "o.l").write_text(lex)
        fo = subprocess.run([flex, "-o", str(tmp / "hlsl.yy.c"), str(tmp / "o.l")], capture_output=True, text=True)
        check("flex builds the scanner", fo.returncode == 0, fo.stderr)
        if True:
            V = wine / "libs/vkd3d"
            inc = tmp / "inc"
            (inc / "wine").mkdir(parents=True)
            shutil.copy(wine / "include/wine/rbtree.h", inc / "wine")
            shutil.copy(wine / "include/wine/list.h", inc / "wine")
            (inc / "config.h").write_text((V / "config.h").read_text() + "\n#define HAVE_SYNC_ADD_AND_FETCH 1\n#define HAVE_SYNC_BOOL_COMPARE_AND_SWAP 1\n"
                                          "#define HAVE_BUILTIN_CLZ 1\n#define HAVE_BUILTIN_CTZ 1\n#define HAVE_BUILTIN_ADD_OVERFLOW 1\n"
                                          "#define HAVE_BUILTIN_POPCOUNT 1\n#define HAVE_STRTOF_L 1\n#undef HAVE__STRTOF_L\n#undef HAVE__STRTOD_L\n#include <xlocale.h>\n")
            (inc / "windows.h").write_text(r'''/* host stand-in for the Windows names vkd3d-shader uses outside its _WIN32 blocks (this check only) */
#ifndef HOST_STUB_WINDOWS_H
#define HOST_STUB_WINDOWS_H
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdlib.h>
typedef int32_t HRESULT; typedef int BOOL; typedef uint32_t DWORD, UINT, ULONG; typedef int32_t LONG, INT; typedef uint16_t WCHAR;
typedef unsigned char BYTE; typedef float FLOAT; typedef double DOUBLE; typedef uint64_t UINT64, ULONGLONG; typedef int64_t INT64, LONGLONG;
typedef size_t SIZE_T; typedef void *HANDLE;
typedef struct { uint32_t Data1; uint16_t Data2, Data3; uint8_t Data4[8]; } GUID; typedef GUID IID; typedef const IID *REFIID;
#ifndef max
#define max(a, b) (((a) > (b)) ? (a) : (b))
#endif
#ifndef min
#define min(a, b) (((a) < (b)) ? (a) : (b))
#endif
#define CONTAINING_RECORD(address, type, field) ((type *)((char *)(address) - offsetof(type, field)))
#define TRUE 1
#define FALSE 0
#define S_OK ((HRESULT)0)
#define S_FALSE ((HRESULT)1)
#define E_FAIL ((HRESULT)0x80004005)
#define E_NOTIMPL ((HRESULT)0x80004001)
#define E_NOINTERFACE ((HRESULT)0x80004002)
#define E_POINTER ((HRESULT)0x80004003)
#define E_ABORT ((HRESULT)0x80004004)
#define E_INVALIDARG ((HRESULT)0x80070057)
#define E_OUTOFMEMORY ((HRESULT)0x8007000e)
#define DXGI_ERROR_NOT_FOUND ((HRESULT)0x887a0002)
#define DXGI_ERROR_MORE_DATA ((HRESULT)0x887a0003)
#define DXGI_ERROR_UNSUPPORTED ((HRESULT)0x887a0004)
#define DXGI_ERROR_ALREADY_EXISTS ((HRESULT)0x887a0036)
#define FAILED(x) ((HRESULT)(x) < 0)
#define SUCCEEDED(x) ((HRESULT)(x) >= 0)
#endif
''')
            enum = re.compile(r'typedef\s+enum\s+\w*\s*\{.*?\}\s*[\w\s,\*]+;', re.S)
            dx = [e for e in enum.findall((wine / "include/d3dx9shader.h").read_text()) if "D3DXPARAMETER" in e or "D3DXREGISTER" in e]
            (inc / "d3dx9shader.h").write_text("#define D3DPS_VERSION(major, minor) (0xFFFF0000 | ((major) << 8) | (minor))\n"
                                              "#define D3DVS_VERSION(major, minor) (0xFFFE0000 | ((major) << 8) | (minor))\n" + "\n".join(dx) + "\n")
            dc = wine / "build-i386/include/d3dcommon.h"
            (inc / "d3dcommon.h").write_text("\n".join(enum.findall(dc.read_text())) + "\n" if dc.is_file() else "")

            harness = tmp / "harness.c"
            harness.write_text(r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>
#include "vkd3d_shader_private.h"
@HELPER@
@SM1_HELPER@
static char *slurp(const char *path, size_t *n)
{
    FILE *f = fopen(path, "rb"); char *b; long len;
    if (!f) exit(9);
    fseek(f, 0, SEEK_END); len = ftell(f); fseek(f, 0, SEEK_SET);
    b = malloc(len + 1); if (fread(b, 1, len, f) != (size_t)len) exit(9); b[len] = 0; fclose(f); *n = len; return b;
}
int main(int argc, char **argv)
{
    const char *profile = argv[2];
    int reps = atoi(argv[3]), i;
    size_t size;
    char *source = slurp(argv[1], &size);
    for (i = 0; i < reps; ++i)
    {
        struct vkd3d_shader_preprocess_info preprocess_info = {0};
        struct vkd3d_shader_hlsl_source_info hlsl_info = {0};
        struct vkd3d_shader_compile_info compile_info = {0};
        struct vkd3d_shader_compile_option options[1];
        struct vkd3d_shader_code code = {0};
        char *messages = NULL;
        int ret;
        options[0].name = VKD3D_SHADER_COMPILE_OPTION_API_VERSION;
        options[0].value = VKD3D_SHADER_API_VERSION_CURRENT;
        compile_info.type = VKD3D_SHADER_STRUCTURE_TYPE_COMPILE_INFO;
        compile_info.next = &preprocess_info;
        compile_info.source.code = source;
        compile_info.source.size = size;
        compile_info.source_type = VKD3D_SHADER_SOURCE_HLSL;
        compile_info.target_type = profile[3] >= '4' ? VKD3D_SHADER_TARGET_DXBC_TPF : VKD3D_SHADER_TARGET_D3D_BYTECODE;
        compile_info.options = options;
        compile_info.option_count = 1;
        compile_info.log_level = VKD3D_SHADER_LOG_INFO;
        compile_info.source_name = "<anonymous>";
        preprocess_info.type = VKD3D_SHADER_STRUCTURE_TYPE_PREPROCESS_INFO;
        preprocess_info.next = &hlsl_info;
        hlsl_info.type = VKD3D_SHADER_STRUCTURE_TYPE_HLSL_SOURCE_INFO;
        hlsl_info.profile = profile;
        hlsl_info.entry_point = "main";
        ret = vkd3d_shader_compile(&compile_info, &code, &messages);
        if (ret < 0)
            madeira_hlsl_fail_dump(&compile_info, &preprocess_info, profile, "main", 0x1000, messages);
        if (getenv("BCD_TEST_SM1_FALLBACK"))
            ret = madeira_hlsl_sm1_texld_fallback(&compile_info, &hlsl_info, profile, &code, &messages, ret);
        if (ret >= 0 && argc > 4)
        {
            FILE *output = fopen(argv[4], "wb");
            if (!output || fwrite(code.code, 1, code.size, output) != code.size || fclose(output)) return 10;
        }
        printf("compile %d ret=%d\n", i, ret);
        vkd3d_shader_free_messages(messages);
        vkd3d_shader_free_shader_code(&code);
    }
    return 0;
}
""".replace("@HELPER@", helper).replace("@SM1_HELPER@", SM1_HELPER))
            hlsl_parser = gen_src / 'hlsl.tab.c'
            if bison:
                grammar = wine / 'libs/vkd3d/libs/vkd3d-shader/hlsl.y'
                hlsl_parser = tmp / 'hlsl.tab.c'
                subprocess.run([bison, '-d', '-o', str(hlsl_parser), str(grammar)], check=True,
                               capture_output=True, text=True)
            cflags = ["-std=gnu99", "-O1", "-w", "-include", str(inc / "config.h"), "-I" + str(tmp), "-I" + str(V / "include"), "-I" + str(V / "include/private"),
                      "-I" + str(V / "libs/vkd3d-shader"), "-I" + str(gen_src), "-I" + str(inc), "-DLIBVKD3D_SHADER_SOURCE"]
            str_c = "string.c" if (V / "libs/vkd3d-common/string.c").is_file() else "utf8.c"
            common = sorted((V / "libs/vkd3d-shader").glob("*.c")) + [V / "libs/vkd3d-common" / n for n in ("debug.c", "error.c", "memory.c", str_c)]
            common += [hlsl_parser, gen_src / "preproc.tab.c", gen_src / "preproc.yy.c"]
            odir = tmp / "obj"
            odir.mkdir()

            def compile_one(s):
                o = odir / (s.stem + "-" + str(abs(hash(str(s))) % 10**8) + ".o")
                r = subprocess.run([cc] + cflags + ["-c", str(s), "-o", str(o)], capture_output=True, text=True)
                return s, o, r

            with ThreadPoolExecutor(max(2, os.cpu_count() or 2)) as ex:
                built = list(ex.map(compile_one, common + [tmp / "hlsl.yy.c", harness]))
            bad = [(str(s), r.stderr[-600:]) for s, o, r in built if r.returncode != 0]
            check("vkd3d-shader and the extracted helper build on the host", not bad, bad[:2])
            if not bad:
                objs = {s: o for s, o, r in built}
                exe = tmp / "vkd3d-fail"
                r = subprocess.run([cc, "-o", str(exe)] + [str(objs[s]) for s in common] + [str(objs[tmp / "hlsl.yy.c"]), str(objs[harness])],
                                   capture_output=True, text=True)
                check("the host compiler with the helper links", r.returncode == 0, r.stderr[-600:])
                if r.returncode == 0:
                    def failed(out):
                        return len(out) == 1 and re.fullmatch(r"compile 0 ret=-\d+", out[0]) is not None

                    def run(source, profile="ps_3_0", reps=1, key=None):
                        f = tmp / "shader.hlsl"
                        f.write_text(source)
                        env = dict(os.environ)
                        env.pop("MADEIRA_HLSL_FAIL_DUMP", None)
                        if key is not None:
                            env["MADEIRA_HLSL_FAIL_DUMP"] = key
                        p = subprocess.run([str(exe), str(f), profile, str(reps)], capture_output=True, text=True, env=env)
                        return p.returncode, p.stdout.splitlines(), [l.split(" ", 1)[1] if " " in l else l for l in p.stderr.splitlines()]

                    bad_src = ("#define COL float4(1, 0, 0, 1)\n"
                               "float4 helper(float4 a)\n"
                               "{\n"
                               "    return a * 2;\n"
                               "}\n"
                               "float4 main(float4 p : TEXCOORD0) : COLOR\n"
                               "{\n"
                               "    float4 r = helper(p) + COL;\n"
                               "    return r + undeclared_thing;\n"
                               "}\n")
                    good_src = bad_src.replace("undeclared_thing", "p")
                    rc, out, err = run(bad_src)
                    check("key unset: the shader fails as before and nothing is printed", rc == 0 and failed(out) and not err, (rc, out, err[:3]))
                    rc, out, err = run(bad_src, key="0")
                    check("key 0: nothing is printed either", rc == 0 and failed(out) and not err, (rc, out, err[:3]))
                    rc, out, err = run(good_src, key="1")
                    check("key set, a shader that compiles: nothing is printed", rc == 0 and out == ["compile 0 ret=0"] and not err, (rc, out, err[:3]))
                    rc, out, err = run(bad_src, key="1")
                    fl = [l for l in err if "[hlsl-fail]" in l]
                    msg = [l for l in fl if "<anonymous>:" in l and "| " not in l]
                    numbered = {int(m.group(1)): m.group(2) for m in (re.search(r"\[hlsl-fail\]\s+(\d+)\| (.*)", l) for l in fl) if m}
                    cited = int(re.search(r"<anonymous>:(\d+):", msg[0]).group(1)) if msg else 0
                    check("key set: a header with the profile, entry, flags and size, then the compiler's text", len(fl) > 3 and
                          '[hlsl-fail] profile="ps_3_0" entry="main" flags=0x1000 bytes=%d' % len(bad_src) in fl[0] and bool(msg), fl[:4])
                    check("the dump has every preprocessed line, numbered, with the macro expanded in place (the #define line stays an empty line: numbers stay aligned)",
                          set(range(1, 11)) <= set(numbered) and "float4 ( 1 , 0 , 0 , 1 )" in numbered.get(8, "") and "helper ( p )" in numbered.get(8, ""), numbered)
                    check("the line the error cites holds the offending name",
                          cited == 9 and "undeclared_thing" in numbered.get(cited, ""), (cited, numbered.get(cited), msg[:1]))
                    check("the compile result is unchanged by the dump (still failed)", rc == 0 and failed(out), out)
                    rc, out, err = run(bad_src, key="1", reps=5)
                    check("a process dumps 3 failures at most", len([l for l in err if "profile=" in l]) == 3 and out[-1].startswith("compile 4 ret=-") and out[-1] != "compile 4 ret=0", (len(err), out))
                    long_src = "".join("static const float c%d = %d.0;\n" % (i, i) for i in range(1000)) + bad_src
                    rc, out, err = run(long_src, key="1")
                    nums = [int(m.group(1)) for m in (re.search(r"\[hlsl-fail\]\s+(\d+)\| ", l) for l in err) if m]
                    check("a 1010-line shader: the dump stops at 800 lines (or 64 KB) with a note",
                          rc == 0 and nums and max(nums) <= 800 and any("the dump stops here" in l for l in err), (max(nums) if nums else None, err[-2:]))
                    wide_src = "float4 main() : COLOR { return float4(0, 0, 0, 0) + " + "float4(1, 1, 1, 1) + " * 40 + " undeclared_wide; }\n"
                    rc, out, err = run(wide_src, key="1")
                    wide = [l for l in err if re.search(r"\[hlsl-fail\]\s+1\| ", l)]
                    check("a 700-character line is cut at 600", rc == 0 and len(wide) == 1 and 600 <= len(wide[0].split("| ", 1)[1]) <= 600, [len(w) for w in wide])

                    def compile_shader(source, profile, retry=False):
                        shader = tmp / "sm1.hlsl"
                        output = tmp / "sm1.bin"
                        output.unlink(missing_ok=True)
                        shader.write_text(source)
                        env = dict(os.environ, MADEIRA_HLSL_FAIL_DUMP="1")
                        env.pop("BCD_TEST_SM1_FALLBACK", None)
                        if retry:
                            env["BCD_TEST_SM1_FALLBACK"] = "1"
                        result = subprocess.run([str(exe), str(shader), profile, "1", str(output)],
                                                capture_output=True, text=True, env=env, check=True)
                        return result.stdout.splitlines(), result.stderr, output.read_bytes() if output.is_file() else b""

                    texture = ("sampler2D texSampler : register(s0);\n"
                               "float4 main(float2 uv : TEXCOORD0) : COLOR { return tex2D(texSampler, uv); }\n")
                    direct = compile_shader(texture, "ps_2_0")
                    for profile, error in (("ps_1_1", "E7002"), ("ps_1_4", "E7008")):
                        original = compile_shader(texture, profile)
                        retried = compile_shader(texture, profile, retry=True)
                        check(profile + " texld retry emits the same bytecode as direct ps_2_0",
                              failed(original[0]) and error in original[1] and '"texld"' in original[1]
                              and retried[0] == ["compile 0 ret=0"] and "[hlsl-sm1-fallback]" in retried[1]
                              and len(direct[2]) > 4 and retried[2] == direct[2],
                              (original[:2], retried[:2], len(direct[2])))
                    plain = "float4 main() : COLOR { return float4(0, 0, 0, 1); }"
                    original = compile_shader(plain, "ps_1_4")
                    retried = compile_shader(plain, "ps_1_4", retry=True)
                    check("a valid ps_1_4 shader keeps its bytecode and does not retry",
                          len(original[2]) > 4 and original == retried)
                    original_error = compile_shader(bad_src, "ps_1_4")
                    retried_error = compile_shader(bad_src, "ps_1_4", retry=True)
                    check("an unrelated error keeps its diagnostics and does not retry",
                          failed(original_error[0]) and original_error == retried_error)

                    if bison:
                        def compile_binding(binding):
                            return compile_shader("Texture2D<float4> tex " + binding + ";\n"
                                                  "float4 main() : SV_Target { return tex.Load(int3(0, 0, 0)); }\n", "ps_4_0")

                        one = compile_binding(": register(ps, t3)")
                        for binding in (": register(ps, t3) : register(vs, t6)",
                                        ": register(vs, t6) : register(ps, t3)"):
                            both = compile_binding(binding)
                            check("cross-stage register attributes keep the pixel binding: " + binding,
                                  both[0] == one[0] == ["compile 0 ret=0"] and len(one[2]) > 4 and both[2] == one[2], both[:2])
                        conflict = compile_binding(": register(ps, t3) : register(ps, t6)")
                        check("two active register attributes still report the conflict",
                              failed(conflict[0]) and "Multiple register() reservations" in conflict[1], conflict[:2])

                    codegen = (wine / HALF_FILE).read_text()
                    half_ok = True
                    for op in ('ADD', 'MUL'):
                        head = (f'        case HLSL_OP2_{op}:\n'
                                '            switch (dst_type->e.numeric.type)\n'
                                '            {\n')
                        call = f'                    generate_vsir_instr_expr_single_instr_op(ctx, program, expr, VSIR_OP_{op}, 0, 0, true);\n'
                        half_ok = half_ok and any(codegen.count(head + cases + call) == 1 for cases in (
                            '                case HLSL_TYPE_HALF:\n                case HLSL_TYPE_FLOAT:\n',
                            '                case HLSL_TYPE_FLOAT:\n                case HLSL_TYPE_HALF:\n'))
                    check('SM4 add and multiply each handle HLSL_TYPE_HALF', half_ok)

                    def compile_sm4(exe, source):
                        shader = tmp / 'arith.hlsl'
                        output = tmp / 'arith.dxbc'
                        output.unlink(missing_ok=True)
                        shader.write_text(source)
                        result = subprocess.run([str(exe), str(shader), 'ps_4_0', '1', str(output)], capture_output=True, text=True)
                        return result.returncode == 0 and output.is_file(), output.read_bytes() if output.is_file() else b''

                    for suffix in ('', '3'):
                        half = f'half{suffix} main(half{suffix} x : TEXCOORD0) : SV_Target {{ return x * x + x; }}'
                        flt = half.replace('half', 'float')
                        original = compile_sm4(exe, flt)
                        converted = compile_sm4(exe, half)
                        check('SM4 half' + suffix + ' add/multiply match floating-point DXBC',
                              original[0] and original[1].startswith(b'DXBC') and converted == original)

    mingw = Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin"
    build_dir = wine / "build-i386"
    if not (mingw / "i686-w64-mingw32-gcc").is_file() or not (build_dir / "include").is_dir():
        print("skip: the PE compile needs llvm-mingw and the full tree's wine/build-i386 (the Mac)")
    else:
        f = tmp / "vkd3d_utils_main.c"
        f.write_text(utils_src)
        env = dict(os.environ, PATH=str(mingw) + os.pathsep + os.environ["PATH"])
        cmd = ["i686-w64-mingw32-gcc", "-D__STDC__", "-c", "-o", str(tmp / "u.o"), str(f),
               "-I" + str(build_dir / "libs/vkd3d"), "-I" + str(wine / "libs/vkd3d"), "-I" + str(build_dir / "include"), "-I" + str(wine / "include"),
               "-I" + str(wine / "include/msvcrt"), "-I" + str(wine / "libs/vkd3d/include"), "-I" + str(wine / "libs/vkd3d/include/private"),
               "-I" + str(wine / "libs/vkd3d/libs/vkd3d"), "-I" + str(wine / "libs/vkd3d/libs/vkd3d-shader"), "-I" + str(wine / "libs/vkd3d/libs/vkd3d-utils"),
               "-D_UCRT", "-DWINE_NO_NAMELESS_EXTENSION", "-DLIBVKD3D_SOURCE", "-DLIBVKD3D_SHADER_SOURCE", "-DLIBVKD3D_UTILS_SOURCE", "-D__WINE_PE_BUILD",
               "-Wall", "-target", "i686-windows", "-fuse-ld=lld", "--no-default-config", "-fno-strict-aliasing", "-Wno-microsoft-enum-forward-reference",
               "-ffunction-sections", "-fasync-exceptions", "-ffp-exception-behavior=maytrap", "-fms-hotpatch", "-fno-omit-frame-pointer",
               "-mlong-double-64", "-O2"]
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
        check("vkd3d_utils_main.c compiles for the i386 farm with the build's flags (no error, no warning)",
              r.returncode == 0 and not r.stderr.strip(), r.stderr[-800:])

print("PASS: a refused shader can be dumped" if ok else "FAILED: vkd3d hlsl fail dump")
sys.exit(0 if ok else 1)
