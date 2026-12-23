#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# Portions copyright 2026 125hz: code taken from https://github.com/willfaust/Madeira (pull request #575, tests/host/check-fx2-effects.py)
# under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""The effect writer of the Wine tree's vkd3d-shader: the fx_2_0 writer of Wine fork commits 8be7412f882 + ddf92babc5b by 125hz
(willfaust/wine#71, Madeira #575: sampler initializers, pass assignments and the resource records d3dx9 reads them from) and BCD's
compile-state reset on top (every shader of an effect compiled from the state a fresh context has). Keyless: it acts on effects
that failed to compile before (fx_2_0) or compiled to wrong shaders (fx_4_0 / fx_5_0); MADEIRA_FX_WRITER=0 turns it off.

An effect compiled from text at run time (D3DXCreateEffect on a .fx source) goes Wine's d3dx9 -> d3dcompiler -> vkd3d-shader, target
fx_2_0. Release 1.19 stopped at the first sampler with a state block ("E5017: Aborting due to not yet implemented feature: Writing
fx_2_0 sampler objects initializers is not implemented") and at every pass with assignments ("Write pass assignments"): AstroTripper
(32-bit, Send Log 41T6YN, build 653) got no effect and called GetParameterByName on the NULL effect 0.2 s later. Every shader of an
effect is compiled in the one context the effect was parsed in, and the code generator keeps state between compiles: a later fx_2_0
shader carried an earlier one's literal `def`s over its own constants, and every fx_4_0 / fx_5_0 shader, the first too, read its
constant buffers behind the layout the effect binds. vkd3d-shader is linked into wined3d.dll, which the d3dcompiler modules import;
the i386 farm builds it from this tree, the 64-bit wined3d.dll is a shipped file and does not change.

With a C compiler, bison 3 or later, flex and Wine's generated headers (wine/build-native/include, $WINE_GEN_INCLUDE or
~/madeira-bcd/wine/build-native/include), the tree's vkd3d-shader is built for the host, and a driver compiles
HLSL the way D3DCompile2VKD3D does:
  - upstream's sample effect and an AstroTripper-like one (six sampler state blocks, pass shaders, named and boolean states) compile
    to fx_2_0 and read back the way dlls/d3dx9_36/effect.c reads them: states follow their counts, Texture = <t> is an object whose
    resource record names the parameter, each pass shader is an object whose resource record carries SM3 bytecode, a vector state
    is a column of its components, object ids are unique and the records end at the file's end;
  - every shader of every effect of a corpus (fx_2_0: the two above, two techniques sharing a vertex shader, literals and uniforms
    that collided, sin/cos, separate texture and sampler objects, shader parameters, reserved registers; fx_4_0 / fx_5_0: constant
    buffers, globals, textures, two buffers, shader variables, a geometry shader, a legacy sampler) is byte for byte the same
    function compiled alone with the same profile, and the same tree without the reset gets some of them wrong (the check bites);
  - MADEIRA_FX_WRITER=0: the two effects are refused with the two E5017 messages; other values keep the writer on.
"""
from pathlib import Path
import concurrent.futures
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
REL = "libs/vkd3d/libs/vkd3d-shader/fx.c"
failures = []


def check(what, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)[:2500]) if detail and not cond else ""))
    if not cond:
        failures.append(what)


def finish():
    print("FAILED: vkd3d fx_2_0 effects" if failures else "PASS: vkd3d fx_2_0 effects")
    sys.exit(1 if failures else 0)


cands = [root / "wine", Path(os.environ["WINE_SRC"]) if os.environ.get("WINE_SRC") else None, Path.home() / "madeira-bcd/wine"]
wine = next((c for c in cands if c and (c / REL).is_file()), None)
if not wine:
    print("SKIP: no Wine tree here (wine/, WINE_SRC or ~/madeira-bcd/wine)")
    finish()


# ---- the host build
def find_bison():
    for b in ("/usr/local/opt/bison/bin/bison", "/opt/homebrew/opt/bison/bin/bison", shutil.which("bison") or ""):
        if not b or not Path(b).is_file():
            continue
        v = subprocess.run([b, "--version"], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout
        m = re.search(r"(\d+)\.(\d+)", v)
        if m and int(m.group(1)) >= 3:
            return b
    return None


cc = os.environ.get("CC") or shutil.which("clang") or shutil.which("cc")
bison, flex = find_bison(), shutil.which("flex")
gen = next((g for g in ([Path(os.environ["WINE_GEN_INCLUDE"])] if os.environ.get("WINE_GEN_INCLUDE") else []) +
            [wine / "build-native/include"]
            if (g / "d3dcommon.h").is_file() and (g / "objidlbase.h").is_file()), None)
if not (cc and bison and flex and gen):
    print("SKIP: the compiled part needs a C compiler, bison 3+, flex and Wine's generated headers (cc=%s bison=%s flex=%s headers=%s)"
          % (bool(cc), bool(bison), bool(flex), bool(gen)))
    finish()

DRIVER = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "vkd3d_common.h"   /* VKD3D_SHADER_API_VERSION_CURRENT, as vkd3d-utils gets it */
#include "vkd3d_shader.h"
/* fxc PROFILE IN OUT [ENTRY|-]: the options D3DCompile2VKD3D sets without D3DCOMPILE_DEBUG (vkd3d-utils/vkd3d_utils_main.c). */
static enum vkd3d_shader_target_type target_for(const char *p)
{
    if (!strncmp(p, "fx_", 3)) return VKD3D_SHADER_TARGET_FX;
    if ((p[0] == 'v' || p[0] == 'p') && p[1] == 's' && p[2] == '_' && p[3] >= '1' && p[3] <= '3') return VKD3D_SHADER_TARGET_D3D_BYTECODE;
    return VKD3D_SHADER_TARGET_DXBC_TPF;
}
int main(int argc, char **argv)
{
    struct vkd3d_shader_compile_option options[2] = {
        {VKD3D_SHADER_COMPILE_OPTION_API_VERSION, VKD3D_SHADER_API_VERSION_CURRENT},
        {VKD3D_SHADER_COMPILE_OPTION_STRIP_DEBUG, 1},
    };
    struct vkd3d_shader_hlsl_source_info hlsl = {0};
    struct vkd3d_shader_compile_info info = {0};
    struct vkd3d_shader_code out = {0};
    char *messages = NULL, *data;
    long size;
    FILE *f;
    int ret;
    if (argc < 4 || !(f = fopen(argv[2], "rb"))) return 2;
    fseek(f, 0, SEEK_END); size = ftell(f); fseek(f, 0, SEEK_SET);
    if (!(data = malloc(size + 1)) || fread(data, 1, size, f) != (size_t)size) return 2;
    fclose(f);
    info.type = VKD3D_SHADER_STRUCTURE_TYPE_COMPILE_INFO;
    info.source.code = data;
    info.source.size = size;
    info.options = options;
    hlsl.type = VKD3D_SHADER_STRUCTURE_TYPE_HLSL_SOURCE_INFO;
    hlsl.profile = argv[1];
    hlsl.entry_point = argc > 4 && strcmp(argv[4], "-") ? argv[4] : NULL;
    info.next = &hlsl;
    info.source_type = VKD3D_SHADER_SOURCE_HLSL;
    info.target_type = target_for(argv[1]);
    info.option_count = 2;
    info.log_level = VKD3D_SHADER_LOG_INFO;
    info.source_name = "<anonymous>";
    ret = vkd3d_shader_compile(&info, &out, &messages);
    if (messages && *messages) fputs(messages, stderr);
    vkd3d_shader_free_messages(messages);
    if (ret < 0) { fprintf(stderr, "vkd3d_shader_compile: %d\n", ret); return 1; }
    if (!(f = fopen(argv[3], "wb"))) return 2;
    fwrite(out.code, 1, out.size, f);
    fclose(f);
    vkd3d_shader_free_shader_code(&out);
    return 0;
}
'''


def build(tmp):
    """Builds fxc-new (this tree) and fxc-noreset (this tree without the compile-state reset: what the check must catch).
    Returns {name: path}."""
    before = len(failures)
    vk = tmp / "w/libs/vkd3d"
    shutil.copytree(wine / "libs/vkd3d", vk)
    sh = vk / "libs/vkd3d-shader"
    o = tmp / "obj"
    o.mkdir()
    for base, kind in (("hlsl", "y"), ("preproc", "y")):
        r = subprocess.run([bison, "-o", str(o / f"{base}.tab.c"), f"--defines={o / f'{base}.tab.h'}", str(sh / f"{base}.y")],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
        check(f"bison generates {base}.tab.c", r.returncode == 0, r.stderr[-800:])
    for base in ("hlsl", "preproc"):
        r = subprocess.run([flex, f"-o{o / f'{base}.yy.c'}", str(sh / f"{base}.l")], capture_output=True, text=True)
        check(f"flex generates {base}.yy.c", r.returncode == 0, r.stderr[-800:])
    if len(failures) > before:
        return {}
    cflags = ["-O1", "-w", f"-I{o}", f"-I{vk}", f"-I{vk / 'include'}", f"-I{vk / 'include/private'}", f"-I{sh}", f"-I{gen}",
              f"-I{wine / 'include'}", "-DWINE_NO_NAMELESS_EXTENSION", "-DLIBVKD3D_SHADER_SOURCE", "-D__WINESRC__", "-DWINE_UNIX_LIB",
              "-DHAVE_SYNC_ADD_AND_FETCH=1", "-DHAVE_SYNC_BOOL_COMPARE_AND_SWAP=1"]
    if sys.platform == "darwin":
        cflags += ["-DHAVE_STRTOF_L=1", "-UHAVE__STRTOF_L", "-UHAVE__STRTOD_L", "-include", "xlocale.h"]
    sources = sorted(p for p in sh.glob("*.c") if p.name != "fx.c")
    common_str = "string.c" if (vk / "libs/vkd3d-common/string.c").is_file() else "utf8.c"
    sources += [vk / "libs/vkd3d-common" / n for n in ("debug.c", "error.c", "memory.c", common_str)]
    sources += [o / "hlsl.tab.c", o / "hlsl.yy.c", o / "preproc.tab.c", o / "preproc.yy.c"]
    units = [(s, o / (s.stem.replace(".", "_") + ".o")) for s in sources]
    tree = (sh / "fx.c").read_text()
    (o / "fx-new.c").write_text(tree)
    units.append((o / "fx-new.c", o / "fx-new.o"))
    if tree.count("    if (bcd_reset_effect_enabled()) bcd_reset_effect_shader(ctx);\n") == 1:
        (o / "fx-noreset.c").write_text(tree.replace("    if (bcd_reset_effect_enabled()) bcd_reset_effect_shader(ctx);\n", "    (void)0;\n"))
        units.append((o / "fx-noreset.c", o / "fx-noreset.o"))
    (o / "fxc.c").write_text(DRIVER)
    units.append((o / "fxc.c", o / "fxc.o"))

    def compile_one(u):
        s, obj = u
        extra = [f"-I{sh}"] if s.parent == o else []
        r = subprocess.run([cc, *cflags, *extra, "-c", "-o", str(obj), str(s)], capture_output=True, text=True)
        return s.name, r.returncode, r.stderr[-1200:]

    with concurrent.futures.ThreadPoolExecutor(max_workers=int(os.environ.get("BCD_HOST_JOBS", "4"))) as ex:
        results = list(ex.map(compile_one, units))
    bad = [(n, e) for n, rc, e in results if rc]
    check(f"vkd3d-shader's {len(units)} units compile for the host", not bad, bad[:2])
    if bad:
        return {}
    common = [str(obj) for s, obj in units if obj.name not in ("fx-new.o", "fx-noreset.o")]
    out = {}
    for name in ("new", "noreset"):
        if not (o / f"fx-{name}.o").is_file():
            continue
        exe = tmp / f"fxc-{name}"
        r = subprocess.run([cc, "-o", str(exe), *common, str(o / f"fx-{name}.o"), "-lm", "-lpthread"], capture_output=True, text=True)
        check(f"the {name} writer links", r.returncode == 0, r.stderr[-1200:])
        if r.returncode == 0:
            out[name] = exe
    return out


def compile_with(exe, profile, text, tmp, tag, entry="-", writer=None):
    """writer: the value of MADEIRA_FX_WRITER for this run (None: unset)."""
    s = tmp / f"{tag}.hlsl"
    s.write_text(text)
    out = tmp / f"{tag}.bin"
    if out.exists():
        out.unlink()
    env = {k: v for k, v in os.environ.items() if k != "MADEIRA_FX_WRITER"}
    if writer is not None:
        env["MADEIRA_FX_WRITER"] = writer
    r = subprocess.run([str(exe), profile, str(s), str(out), entry], capture_output=True, text=True, timeout=120, env=env)
    return r.returncode, (out.read_bytes() if r.returncode == 0 and out.is_file() else None), r.stderr


# ---- reading an fx_2_0 binary the way dlls/d3dx9_36/effect.c does (upstream's reader)
# d3dx9shader.h
PT_INT, PT_FLOAT, PT_TEXTURE, PT_SAMPLER, PT_SAMPLERCUBE, PT_PIXELSHADER, PT_VERTEXSHADER = 2, 3, 5, 10, 14, 15, 16
PC_MATRIX_ROWS, PC_OBJECT = 2, 4
# dlls/d3dx9_36/effect.c state_table indices
OP_ZENABLE, OP_ZWRITEENABLE, OP_SRCBLEND, OP_DESTBLEND, OP_CULLMODE, OP_ALPHABLENDENABLE, OP_MATERIALDIFFUSE = 0, 3, 6, 7, 8, 13, 127
OP_VERTEXSHADER, OP_PIXELSHADER, OP_TEXTURE, OP_ADDRESSU, OP_ADDRESSV, OP_MAGFILTER, OP_MINFILTER, OP_MIPFILTER = 146, 147, 164, 165, 166, 169, 170, 171
VS_3_0, PS_3_0 = 0xfffe0300, 0xffff0300


class Reader:
    def __init__(self, data):
        self.d = data
        tag, size = struct.unpack_from("<II", data, 0)
        check("the binary starts with the fx_2_0 tag", tag == 0xfeff0901, hex(tag))
        self.base = 8
        self.pos = 8 + size

    def u32(self):
        v = struct.unpack_from("<I", self.d, self.pos)[0]
        self.pos += 4
        return v

    def at(self, off):
        return struct.unpack_from("<I", self.d, self.base + off)[0]

    def name(self, off):
        n = self.at(off)
        return self.d[self.base + off + 4:self.base + off + 4 + n].rstrip(b"\0").decode() if n else ""

    def typedef(self, off):
        t, c, no, so, ec = struct.unpack_from("<5I", self.d, self.base + off)
        rows = cols = None
        if c in (0, PC_MATRIX_ROWS, 3):
            rows, cols = struct.unpack_from("<II", self.d, self.base + off + 20)
        return dict(type=t, cls=c, name=self.name(no), elems=ec, rows=rows, cols=cols)

    def state(self):
        op, index, to, vo = self.u32(), self.u32(), self.u32(), self.u32()
        return dict(op=op, index=index, td=self.typedef(to), value=self.at(vo), vo=vo)

    def data(self):
        size = self.u32()
        blob = self.d[self.pos:self.pos + size]
        self.pos += (size + 3) & ~3
        return blob


def read_effect(data):
    """The whole structure: parameters (with sampler states), techniques, passes, object records and resources."""
    rd = Reader(data)
    nparams, ntech, _nshaders, nobjects = rd.u32(), rd.u32(), rd.u32(), rd.u32()
    eff = dict(params=[], techniques=[], records=[], resources=[], nobjects=nobjects)
    for i in range(nparams):
        to, vo, _flags, nann = rd.u32(), rd.u32(), rd.u32(), rd.u32()
        td = rd.typedef(to)
        for _ in range(nann):
            rd.u32(); rd.u32()
        p = dict(td=td, vo=vo, states=None, value=None)
        if PT_SAMPLER <= td["type"] <= PT_SAMPLERCUBE:
            save = rd.pos
            rd.pos = rd.base + vo
            count = rd.u32()
            p["states"] = [rd.state() for _ in range(count)]
            rd.pos = save
        elif td["type"] == PT_TEXTURE:
            p["value"] = rd.at(vo)
        eff["params"].append(p)
    for _ in range(ntech):
        no, nann, npass = rd.u32(), rd.u32(), rd.u32()
        for _ in range(nann):
            rd.u32(); rd.u32()
        tech = dict(name=rd.name(no), passes=[])
        for _ in range(npass):
            pn, pann, nstates = rd.u32(), rd.u32(), rd.u32()
            for _ in range(pann):
                rd.u32(); rd.u32()
            tech["passes"].append(dict(name=rd.name(pn), states=[rd.state() for _ in range(nstates)]))
        eff["techniques"].append(tech)
    nrecords, nresources = rd.u32(), rd.u32()
    for _ in range(nrecords):
        eff["records"].append((rd.u32(), rd.data()))
    for _ in range(nresources):
        tech, index, elem, sidx, usage = rd.u32(), rd.u32(), rd.u32(), rd.u32(), rd.u32()
        eff["resources"].append(dict(key=(tech, index, elem, sidx), usage=usage, blob=rd.data()))
    eff["end"], eff["size"] = rd.pos, len(data)
    return eff


SAMPLE = r'''
texture ColorTex;
float4 Tint = float4(1, 1, 1, 1);

sampler2D ColorSampler
{
    Texture = <ColorTex>;
    AddressU = Clamp;
    MinFilter = Linear;
    MagFilter = Point;
};

void VSMain(in float4 pos : POSITION, in float2 uv : TEXCOORD0,
            out float4 opos : POSITION, out float2 ouv : TEXCOORD0)
{
    opos = pos;
    ouv = uv;
}

float4 PSMain(in float2 uv : TEXCOORD0) : COLOR0
{
    return tex2D(ColorSampler, uv) * Tint;
}

float4 PSDark(in float2 uv : TEXCOORD0) : COLOR0
{
    return tex2D(ColorSampler, uv) * 0.5;
}

technique Blit
{
    pass P0
    {
        VertexShader = compile vs_3_0 VSMain();
        PixelShader = compile ps_3_0 PSMain();
        ZEnable = 0;
        AlphaBlendEnable = false;
        CullMode = None;
    }
    pass P1
    {
        PixelShader = compile ps_3_0 PSDark();
        VertexShader = compile vs_3_0 VSMain();
        ZWriteEnable = false;
        MaterialDiffuse = float4(1, 0.5, 0.25, 1);
        ZEnable = true;
    }
}
'''

# Shaped like the effect AstroTripper builds at start (41T6YN: shared matrices bound to registers, six sampler state blocks,
# one technique with pass assignments); the game's own source is not in the log beyond its first bytes.
ASTRO = r'''#define zzzpow( a, b ) pow((a),(b))

shared float4x4 projTM: register(c0);
shared float4x4 worldTM: register(c4);
shared float4 invprojTM[ 4 ];
float4 fogColor = float4(0.2, 0.3, 0.4, 1);
float glow = 0.5;

texture tex0;
texture tex1;
texture tex2;
texture tex3;
texture tex4;
texture tex5;

sampler2D s0 { Texture = <tex0>; MinFilter = Linear; MagFilter = Linear; MipFilter = Linear; AddressU = Wrap; AddressV = Wrap; };
sampler2D s1 { Texture = <tex1>; MinFilter = Point; MagFilter = Point; MipFilter = None; AddressU = Clamp; AddressV = Clamp; };
sampler2D s2 { Texture = <tex2>; MinFilter = Linear; MagFilter = Linear; AddressU = Clamp; AddressV = Clamp; };
sampler2D s3 { Texture = <tex3>; MinFilter = Anisotropic; MagFilter = Linear; MipFilter = Linear; };
sampler2D s4 { Texture = <tex4>; AddressU = Mirror; AddressV = Mirror; };
sampler2D s5 { Texture = <tex5>; MinFilter = Linear; MagFilter = Linear; MipFilter = Point; AddressU = Border; };

struct VSOut { float4 pos : POSITION; float2 uv : TEXCOORD0; float fog : TEXCOORD1; };

VSOut VSMain(float4 pos : POSITION, float2 uv : TEXCOORD0)
{
    VSOut o;
    o.pos = mul(mul(pos, worldTM), projTM);
    o.uv = uv;
    o.fog = saturate(o.pos.z * invprojTM[2].z);
    return o;
}

float4 PSMain(VSOut i) : COLOR0
{
    float4 c = tex2D(s0, i.uv) * tex2D(s1, i.uv) + tex2D(s2, i.uv) * glow;
    c += tex2D(s3, i.uv) * tex2D(s4, i.uv) * tex2D(s5, i.uv);
    c.rgb = lerp(c.rgb, fogColor.rgb, zzzpow(i.fog, 2.0));
    return c;
}

technique Main
{
    pass P0
    {
        VertexShader = compile vs_3_0 VSMain();
        PixelShader = compile ps_3_0 PSMain();
        AlphaBlendEnable = TRUE;
        SrcBlend = SrcAlpha;
        DestBlend = InvSrcAlpha;
        ZWriteEnable = FALSE;
        CullMode = NONE;
    }
}
'''

CORPUS = {
    "fx4-technique": ("fx_4_0", r'''
cbuffer cb0 { float4 color = float4(1, 0, 0, 1); float4x4 wvp; };
Texture2D tex;
SamplerState samp { Filter = MIN_MAG_MIP_LINEAR; AddressU = Wrap; AddressV = Clamp; };
BlendState bs { BlendEnable[0] = FALSE; };
DepthStencilState ds { DepthEnable = FALSE; DepthWriteMask = 0; };
RasterizerState rs { CullMode = None; };
float4 VS(float4 p : POSITION) : SV_Position { return mul(p, wvp); }
float4 PS(float4 p : SV_Position) : SV_Target { return color * tex.Sample(samp, p.xy); }
technique10 T0
{
    pass P0
    {
        SetVertexShader(CompileShader(vs_4_0, VS()));
        SetGeometryShader(NULL);
        SetPixelShader(CompileShader(ps_4_0, PS()));
        SetBlendState(bs, float4(0, 0, 0, 0), 0xffffffff);
        SetDepthStencilState(ds, 0);
        SetRasterizerState(rs);
    }
}
'''),
    "fx5-technique": ("fx_5_0", r'''
cbuffer cb0 { float4 color = float4(0, 1, 0, 1); };
float4 VS(float4 p : POSITION) : SV_Position { return p; }
float4 PS(float4 p : SV_Position) : SV_Target { return color; }
technique11 T0 { pass P0 { SetVertexShader(CompileShader(vs_5_0, VS())); SetPixelShader(CompileShader(ps_5_0, PS())); } }
'''),
}


# Every shader of these effects must be the same function compiled alone (one context compiles all shaders of an effect). fx_2_0:
# the two above, two techniques that share a vertex shader (the second one's got the first pixel shader's `def c1 = 2, 2, 2, 2`),
# a vertex shader literal over a pixel shader uniform, two uniforms that ended on one register, sin/cos constants, separate
# texture and sampler objects (combined samplers the compile adds to the globals), shader parameters, reserved registers.
# fx_4_0 / fx_5_0: every shader read its constant buffers behind the layout the effect binds, the first one too.
EFFECTS = {
    "sample": ("fx_2_0", SAMPLE),
    "astro": ("fx_2_0", ASTRO),
    "two-techniques": ("fx_2_0", r'''
float4x4 wvp;
float4 colour = float4(1, 1, 1, 1);
texture tex;
sampler2D smp { Texture = <tex>; MinFilter = Linear; MagFilter = Linear; };
struct VSO { float4 pos : POSITION; float2 uv : TEXCOORD0; };
VSO VS(float4 pos : POSITION, float2 uv : TEXCOORD0) { VSO o; o.pos = mul(pos, wvp); o.uv = uv; return o; }
float4 PSBright(float2 uv : TEXCOORD0) : COLOR0 { return tex2D(smp, uv) * colour * 2.0; }
float4 PSDim(float2 uv : TEXCOORD0) : COLOR0 { return tex2D(smp, uv) * 0.5; }
technique Bright { pass P { VertexShader = compile vs_2_0 VS(); PixelShader = compile ps_2_0 PSBright(); } }
technique Dim { pass P { VertexShader = compile vs_2_0 VS(); PixelShader = compile ps_2_0 PSDim(); } }
'''),
    "literal-over-uniform": ("fx_2_0", r'''
float4 colour = float4(1, 0.5, 0.25, 1);
float4 VS(float4 p : POSITION) : POSITION { return p * 0.5; }
float4 PS() : COLOR0 { return colour; }
technique T { pass P { VertexShader = compile vs_2_0 VS(); PixelShader = compile ps_2_0 PS(); } }
'''),
    "two-uniforms-one-register": ("fx_2_0", r'''
float4 a, b, c, d;
float4 VS(float4 p : POSITION) : POSITION { return p + a + b; }
float4 PS() : COLOR0 { return b + c + d; }
technique T { pass P { VertexShader = compile vs_2_0 VS(); PixelShader = compile ps_2_0 PS(); } }
'''),
    "sincos": ("fx_2_0", r'''
float4x4 wvp; float t; float4 k;
float4 VS(float4 p : POSITION) : POSITION { return mul(p, wvp) + sin(t); }
float4 PS(float2 uv : TEXCOORD0) : COLOR0 { return k * cos(uv.x) + 0.25; }
float4 PS2(float2 uv : TEXCOORD0) : COLOR0 { return k * sin(uv.y); }
technique T { pass A { VertexShader = compile vs_2_0 VS(); PixelShader = compile ps_2_0 PS(); } pass B { PixelShader = compile ps_2_0 PS2(); } }
'''),
    "separate-objects": ("fx_2_0", r'''
Texture2D tA; Texture2D tB; SamplerState sLin; float4 k;
struct VSO { float4 p : POSITION; float2 uv : TEXCOORD0; };
VSO VS(float4 p : POSITION, float2 uv : TEXCOORD0) { VSO o; o.p = p; o.uv = uv; return o; }
float4 PS1(VSO i) : COLOR0 { return tA.Sample(sLin, i.uv) + tB.Sample(sLin, i.uv) * k; }
float4 PS2(VSO i) : COLOR0 { return tB.Sample(sLin, i.uv); }
float4 PS3(VSO i) : COLOR0 { return k; }
technique T { pass A { VertexShader = compile vs_3_0 VS(); PixelShader = compile ps_3_0 PS1(); }
              pass B { VertexShader = compile vs_3_0 VS(); PixelShader = compile ps_3_0 PS2(); }
              pass C { PixelShader = compile ps_3_0 PS3(); } }
'''),
    "shader-parameters": ("fx_2_0", r'''
Texture2D tA; SamplerState sLin; float4 k; float4x4 m;
float4 VS(float4 p : POSITION) : POSITION { return mul(p, m) * 0.5; }
float4 PS1(float2 uv : TEXCOORD0) : COLOR0 { return tA.Sample(sLin, uv) * k; }
float4 PS2(float2 uv : TEXCOORD0) : COLOR0 { return tA.Sample(sLin, uv) + 0.25; }
vertexshader vsp = compile vs_3_0 VS();
pixelshader psp = compile ps_3_0 PS1();
technique T { pass A { VertexShader = (vsp); PixelShader = (psp); } pass B { PixelShader = compile ps_3_0 PS2(); } }
'''),
    "reserved-registers": ("fx_2_0", r'''
float4x4 wvp : register(c0); float4 a : register(c10); float4 b; float4 c : register(c4);
sampler2D s5 : register(s5); sampler2D s0;
float4 VS(float4 p : POSITION) : POSITION { return mul(p, wvp) + a + 0.25; }
float4 PS(float2 uv : TEXCOORD0) : COLOR0 { return tex2D(s5, uv) * b + tex2D(s0, uv) * c + 0.75; }
float4 PS2(float2 uv : TEXCOORD0) : COLOR0 { return tex2D(s0, uv) * a; }
technique T { pass A { VertexShader = compile vs_2_0 VS(); PixelShader = compile ps_2_0 PS(); } pass B { PixelShader = compile ps_2_0 PS2(); } }
'''),
    "fx4-two-passes": ("fx_4_0", r'''
cbuffer cb { float4x4 wvp; float4 colA; float4 colB; };
float4 VS(float4 p : POSITION) : SV_Position { return mul(p, wvp); }
float4 PSA(float4 p : SV_Position) : SV_Target { return colA; }
float4 PSB(float4 p : SV_Position) : SV_Target { return colB * 2; }
technique10 T { pass P0 { SetVertexShader(CompileShader(vs_4_0, VS())); SetPixelShader(CompileShader(ps_4_0, PSA())); }
                pass P1 { SetVertexShader(CompileShader(vs_4_0, VS())); SetPixelShader(CompileShader(ps_4_0, PSB())); } }
'''),
    "fx4-globals": ("fx_4_0", r'''
float4x4 wvp; float4 colA; float4 colB; float scale;
float4 VS(float4 p : POSITION) : SV_Position { return mul(p, wvp) * scale; }
float4 PSA(float4 p : SV_Position) : SV_Target { return colA; }
float4 PSB(float4 p : SV_Position) : SV_Target { return colB; }
technique10 A { pass P { SetVertexShader(CompileShader(vs_4_0, VS())); SetPixelShader(CompileShader(ps_4_0, PSA())); } }
technique10 B { pass P { SetPixelShader(CompileShader(ps_4_0, PSB())); SetVertexShader(CompileShader(vs_4_0, VS())); } }
'''),
    "fx4-textures-two-buffers": ("fx_4_0", r'''
cbuffer cb1 { float4 c1; }; cbuffer cb2 { float4 c2; };
Texture2D texA; Texture2D texB; SamplerState smp { Filter = MIN_MAG_MIP_LINEAR; };
float4 PS1(float4 p : SV_Position, float2 uv : TEXCOORD0) : SV_Target { return texA.Sample(smp, uv) + texB.Sample(smp, uv) * c1; }
float4 PS2(float4 p : SV_Position, float2 uv : TEXCOORD0) : SV_Target { return texB.Sample(smp, uv) * c2; }
technique10 T { pass P0 { SetPixelShader(CompileShader(ps_4_0, PS1())); } pass P1 { SetPixelShader(CompileShader(ps_4_0, PS2())); } }
'''),
    "fx4-shader-variables": ("fx_4_0", r'''
cbuffer cb { float4 a; float4 b; };
float4 VS(float4 p : POSITION) : SV_Position { return p + a; }
float4 PS(float4 p : SV_Position) : SV_Target { return b; }
VertexShader vs = CompileShader(vs_4_0, VS());
PixelShader ps = CompileShader(ps_4_0, PS());
technique10 T { pass P { SetVertexShader(vs); SetPixelShader(ps); } }
'''),
    "fx4-geometry-shader": ("fx_4_0", r'''
struct V { float4 p : SV_Position; float4 c : COLOR0; };
cbuffer cb { float4 tint; float scale; };
V VS(float4 p : POSITION) { V o; o.p = p * scale; o.c = tint; return o; }
[maxvertexcount(3)] void GS(triangle V i[3], inout TriangleStream<V> s) { for (int k = 0; k < 3; ++k) { V o = i[k]; o.c *= tint; s.Append(o); } }
float4 PS(V i) : SV_Target { return i.c * tint; }
technique10 T { pass A { SetVertexShader(CompileShader(vs_4_0, VS())); SetGeometryShader(CompileShader(gs_4_0, GS())); SetPixelShader(CompileShader(ps_4_0, PS())); }
                pass B { SetVertexShader(CompileShader(vs_4_0, VS())); SetGeometryShader(NULL); SetPixelShader(CompileShader(ps_4_0, PS())); } }
'''),
    "fx4-legacy-sampler": ("fx_4_1", r'''
sampler2D legacy; float4 k;
float4 PS1(float4 p : SV_Position, float2 uv : TEXCOORD0) : SV_Target { return tex2D(legacy, uv) * k; }
float4 PS2(float4 p : SV_Position, float2 uv : TEXCOORD0) : SV_Target { return tex2D(legacy, uv); }
technique10 T { pass A { SetPixelShader(CompileShader(ps_4_1, PS1())); } pass B { SetPixelShader(CompileShader(ps_4_1, PS2())); } }
'''),
    "fx5-two-passes": ("fx_5_0", r'''
cbuffer cb { float4x4 wvp; float4 colA; float4 colB; };
Texture2D texA; Texture2D texB; SamplerState smp;
float4 VS(float4 p : POSITION) : SV_Position { return mul(p, wvp); }
float4 PSA(float4 p : SV_Position, float2 uv : TEXCOORD0) : SV_Target { return colA * texA.Sample(smp, uv) + texB.Sample(smp, uv); }
float4 PSB(float4 p : SV_Position, float2 uv : TEXCOORD0) : SV_Target { return colB * texB.Sample(smp, uv); }
technique11 T { pass P0 { SetVertexShader(CompileShader(vs_5_0, VS())); SetPixelShader(CompileShader(ps_5_0, PSA())); }
                pass P1 { SetVertexShader(CompileShader(vs_5_0, VS())); SetPixelShader(CompileShader(ps_5_0, PSB())); } }
'''),
}
EFFECTS["fx4-technique"] = CORPUS["fx4-technique"]
EFFECTS["fx5-technique"] = CORPUS["fx5-technique"]
COMPILE2 = re.compile(r"compile\s+([vp]s_\d_\w)\s+(\w+)\s*\(([^)]*)\)")
COMPILE4 = re.compile(r"CompileShader\(\s*(\w+)\s*,\s*(\w+)\s*\(([^)]*)\)\s*\)")


def shader_blobs(profile, data):
    """The shaders inside an effect, in the order the writer wrote them. fx_2_0: the object records of shader parameters (written
    with the parameters) and the usage-0 resource records of the passes; fx_4_0 / fx_5_0: the DXBC containers."""
    if profile == "fx_2_0":
        eff = read_effect(data)
        recs = [b for _, b in eff["records"] if len(b) >= 4 and struct.unpack_from("<I", b, 0)[0] >> 16 in (0xfffe, 0xffff)]
        return recs + [r["blob"] for r in eff["resources"] if r["usage"] == 0]
    out, i = [], 0
    while (i := data.find(b"DXBC", i)) >= 0:
        size = struct.unpack_from("<I", data, i + 24)[0]
        out.append(data[i:i + size])
        i += size
    return out


def shaders_vs_alone(exe, tag, profile, text, tmp):
    """[(function, profile, equal)] for every shader of the effect, or a string saying why it could not be compared."""
    rc, data, err = compile_with(exe, profile, text, tmp, f"{tag}-{exe.name}")
    if rc or not data:
        return "not compiled: " + err.strip()[-300:]
    comps = (COMPILE2 if profile == "fx_2_0" else COMPILE4).findall(text)
    blobs = shader_blobs(profile, data)
    if len(comps) != len(blobs):
        return f"{len(comps)} compile expressions, {len(blobs)} shaders in the effect"
    out = []
    for n, ((prof, fn, args), blob) in enumerate(zip(comps, blobs)):
        if args.strip():
            return f"{fn}: arguments, no stand-alone form"
        r2, alone, e2 = compile_with(exe, prof, text, tmp, f"{tag}-{exe.name}-alone-{n}", fn)
        if r2 or not alone:
            return f"{fn}/{prof} alone: " + e2.strip()[-200:]
        out.append((fn, prof, alone == blob))
    return out


def check_sample(eff):
    """Upstream's read-back of the sample effect."""
    params = eff["params"]
    check("sample: three parameters, one technique", len(params) == 3 and len(eff["techniques"]) == 1)
    if len(params) != 3 or len(eff["techniques"]) != 1:
        return
    check("sample: parameters ColorTex, Tint, ColorSampler", [p["td"]["name"] for p in params] == ["ColorTex", "Tint", "ColorSampler"])
    samp = params[2]
    st = samp["states"] or []
    check("sample: the sampler's four states follow its count, in order",
          [s["op"] for s in st] == [OP_TEXTURE, OP_ADDRESSU, OP_MINFILTER, OP_MAGFILTER], [s["op"] for s in st])
    ids = [params[0]["value"]]
    objs = []
    if len(st) == 4:
        check("sample: Texture = <ColorTex> is an object, the numeric states INT 1x1 (Clamp, Linear, Point)",
              st[0]["td"]["type"] == PT_TEXTURE and st[0]["td"]["cls"] == PC_OBJECT
              and all(s["td"]["type"] == PT_INT and s["td"]["cls"] == PC_MATRIX_ROWS and s["td"]["rows"] == 1 and s["td"]["cols"] == 1
                      for s in st[1:]) and [s["value"] for s in st[1:]] == [3, 2, 1])
        check("sample: sampler states carry index 256", all(s["index"] == 256 for s in st))
        ids.append(st[0]["value"])
        objs.append(((0xffffffff, 2, 0, 0), OP_TEXTURE))
    passes = eff["techniques"][0]["passes"]
    want = [[OP_VERTEXSHADER, OP_PIXELSHADER, OP_ZENABLE, OP_ALPHABLENDENABLE, OP_CULLMODE],
            [OP_PIXELSHADER, OP_VERTEXSHADER, OP_ZWRITEENABLE, OP_MATERIALDIFFUSE, OP_ZENABLE]]
    check("sample: the passes' states", [[s["op"] for s in p["states"]] for p in passes] == want)
    if [[s["op"] for s in p["states"]] for p in passes] == want:
        for pi, p in enumerate(passes):
            for k, s in enumerate(p["states"]):
                if s["op"] in (OP_VERTEXSHADER, OP_PIXELSHADER):
                    ids.append(s["value"])
                    objs.append(((0, pi, 0xffffffff, k), s["op"]))
        md = passes[1]["states"][3]
        check("sample: MaterialDiffuse = float4(...) is FLOAT 4x1 with every component",
              md["td"]["type"] == PT_FLOAT and md["td"]["cls"] == PC_MATRIX_ROWS and md["td"]["rows"] == 4 and md["td"]["cols"] == 1
              and struct.unpack_from("<4f", eff["_data"], 8 + md["vo"]) == (1.0, 0.5, 0.25, 1.0))
        check("sample: ZEnable = 0, AlphaBlendEnable = false, CullMode = None; ZWriteEnable = false, ZEnable = true",
              [s["value"] for s in passes[0]["states"][2:]] == [0, 0, 1]
              and [passes[1]["states"][2]["value"], passes[1]["states"][4]["value"]] == [0, 1])
    check_objects(eff, ids, objs, "sample", records=1, names={(0xffffffff, 2, 0, 0): b"ColorTex\0"})


def check_objects(eff, ids, objs, label, records, names):
    check(f"{label}: {records} object record(s) (the texture parameters)", len(eff["records"]) == records
          and all(oid in ids and not blob for oid, blob in eff["records"]), [(o, len(b)) for o, b in eff["records"]])
    check(f"{label}: one resource record per object state", len(eff["resources"]) == len(objs), (len(eff["resources"]), len(objs)))
    for key, op in objs:
        res = [r for r in eff["resources"] if r["key"] == key]
        if len(res) != 1:
            check(f"{label}: the resource record of {key}", False, len(res))
            continue
        r = res[0]
        if op == OP_TEXTURE:
            check(f"{label}: {key} names its parameter", r["usage"] == 1 and r["blob"] == names.get(key), r["blob"])
        else:
            ver = struct.unpack_from("<I", r["blob"], 0)[0] if len(r["blob"]) >= 4 else 0
            check(f"{label}: {key} carries SM3 bytecode", r["usage"] == 0 and ver == (VS_3_0 if op == OP_VERTEXSHADER else PS_3_0), hex(ver))
    check(f"{label}: object ids unique and below the object count", len(ids) == len(set(ids)) and all(0 < i < eff["nobjects"] for i in ids),
          (ids, eff["nobjects"]))
    check(f"{label}: the records end at the file's end", eff["end"] == eff["size"], (eff["end"], eff["size"]))


def check_astro(eff):
    params = eff["params"]
    samplers = [p for p in params if p["states"] is not None]
    check("AstroTripper-like: six sampler parameters with their states", len(samplers) == 6, len(samplers))
    want_counts = [6, 6, 5, 4, 3, 5]
    check("AstroTripper-like: each sampler's state count", [len(p["states"]) for p in samplers] == want_counts,
          [len(p["states"]) for p in samplers])
    ids, objs = [], []
    for p in params:
        if p["td"]["type"] == PT_TEXTURE:
            ids.append(p["value"])
    names, number = {}, 0
    for idx, p in enumerate(params):
        if p["states"] is None:
            continue
        for k, s in enumerate(p["states"]):
            if s["op"] == OP_TEXTURE:
                ids.append(s["value"])
                objs.append(((0xffffffff, idx, 0, k), OP_TEXTURE))
                names[(0xffffffff, idx, 0, k)] = b"tex%d\0" % number   # sampler sN reads texN
        number += 1
    passes = eff["techniques"][0]["passes"] if eff["techniques"] else []
    check("AstroTripper-like: one pass with seven states",
          len(passes) == 1 and [s["op"] for s in passes[0]["states"]] ==
          [OP_VERTEXSHADER, OP_PIXELSHADER, OP_ALPHABLENDENABLE, OP_SRCBLEND, OP_DESTBLEND, OP_ZWRITEENABLE, OP_CULLMODE])
    if passes and len(passes[0]["states"]) == 7:
        st = passes[0]["states"]
        # D3DBLEND_SRCALPHA 5, D3DBLEND_INVSRCALPHA 6, D3DCULL_NONE 1; TRUE / FALSE by name
        check("AstroTripper-like: TRUE, SrcAlpha, InvSrcAlpha, FALSE, NONE", [s["value"] for s in st[2:]] == [1, 5, 6, 0, 1],
              [s["value"] for s in st[2:]])
        for k in (0, 1):
            ids.append(st[k]["value"])
            objs.append(((0, 0, 0xffffffff, k), st[k]["op"]))
    check_objects(eff, ids, objs, "AstroTripper-like", records=6, names=names)


with tempfile.TemporaryDirectory(prefix="bcd-vkd3d-fx2-") as tmp:
    tmp = Path(tmp)
    exes = build(tmp)
    if "new" not in exes:
        finish()
    new = exes["new"]
    for label, text, checker in (("sample", SAMPLE, check_sample), ("AstroTripper-like", ASTRO, check_astro)):
        rc, data, err = compile_with(new, "fx_2_0", text, tmp, label.replace(" ", "_") + "-new")
        check(f"{label}: the new writer compiles it to fx_2_0", rc == 0 and data, err[-1500:])
        if data:
            eff = read_effect(data)
            eff["_data"] = data
            checker(eff)

    # ---- every shader of an effect is the same function compiled alone
    noreset = exes.get("noreset")
    check("the tree without the reset is built (the comparison below must catch it)", noreset is not None)
    caught = []
    for tag, (profile, text) in EFFECTS.items():
        res = shaders_vs_alone(new, tag, profile, text, tmp)
        if isinstance(res, str):
            check(f"{tag} ({profile}): its shaders are compared with their stand-alone compiles", False, res)
            continue
        check(f"{tag} ({profile}): each of its {len(res)} shaders is byte for byte the function compiled alone",
              all(eq for _, _, eq in res), [f"{fn} ({prof})" for fn, prof, eq in res if not eq])
        if noreset:
            bad = shaders_vs_alone(noreset, tag, profile, text, tmp)
            if not isinstance(bad, str):
                caught += [f"{tag}: {fn} ({prof})" for fn, prof, eq in bad if not eq]
    if noreset:
        must = ["two-techniques: VS (vs_2_0)", "two-uniforms-one-register: PS (ps_2_0)",
                "fx4-two-passes: VS (vs_4_0)", "fx4-two-passes: PSA (ps_4_0)", "fx5-two-passes: VS (vs_5_0)"]
        check("without the reset the comparison fails: " + "; ".join(must), all(m in caught for m in must), caught)

    # ---- MADEIRA_FX_WRITER: "0" gives back the writer before; anything else keeps this one
    for label, text in (("sample", SAMPLE), ("AstroTripper-like", ASTRO)):
        rc, data, err = compile_with(new, "fx_2_0", text, tmp, label.replace(" ", "_") + "-off", writer="0")
        check(f"{label}: MADEIRA_FX_WRITER=0 refuses it with the E5017 messages of the writer before",
              rc != 0 and "Writing fx_2_0 sampler objects initializers is not implemented" in err
              and ("Write pass assignments" in err or "Unsupported assignment type for state" in err),
              err[-600:])
    rc_on, d_on, _ = compile_with(new, "fx_2_0", SAMPLE, tmp, "sample-on")
    for value in ("1", "", "00", " 0", "false"):
        rc, data, err = compile_with(new, "fx_2_0", SAMPLE, tmp, "sample-value", writer=value)
        check(f"MADEIRA_FX_WRITER={value!r} keeps the writer on", rc_on == 0 and rc == 0 and data == d_on, err[-300:])
finish()
