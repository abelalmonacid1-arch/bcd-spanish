#!/usr/bin/env python3
# Modified by BCD 2026-12-17: verify each ARM64EC wrapper against the query table.
"""NVAPI trace and display-name fallback in dxmt/src/nvapi/nvapi.cpp; no Wine runs.

Reads the dxmt submodule's nvapi.cpp (or $DXMT_SRC/src/nvapi/nvapi.cpp), which
tools/build-dxmt-nvapi.sh compiles, and checks: the "[nvapi] query" line goes
through DXMT's Logger instead of stderr, the adapter / display / driver entry
points go through logging wrappers while the per-frame ones (latency, sleep,
UAV overlap) stay direct, GTA V Enhanced's frame-buffer queries resolve, the
core count answers, and the display id falls back for the primary adapter name.
With an arm64ec llvm-mingw ($MINGW, or arm64ec-w64-mingw32-clang++ on PATH) and
the dxmt submodule's external headers it also compiles the file and checks that
every wrapper has an x64-callable entry thunk in the hybrid map. Skipped with
a note when the dxmt sources are not checked out.
"""
from pathlib import Path
import os, re, shutil, struct, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
dxmt = Path(os.environ.get("DXMT_SRC", root / "dxmt"))
nvapi = dxmt / "src/nvapi/nvapi.cpp"
if not nvapi.exists():
    print("SKIP: %s not checked out (set DXMT_SRC)" % nvapi)
    sys.exit(0)

with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    cpp = nvapi
    once = nvapi.read_text()
    assert 'fprintf(stderr, "[nvapi] query' not in once and "Logger::info(line);" in once
    qi = once[once.index('extern "C" __cdecl void *nvapi_QueryInterface(NvU32 id) {'):]
    for fn in ("DISP_GetDisplayIdByDisplayName", "GetAssociatedNvidiaDisplayHandle", "SYS_GetDriverAndBranchVersion",
               "GetDisplayDriverVersion", "EnumPhysicalGPUs", "GPU_GetConnectedDisplayIds",
               "DISP_GetGDIPrimaryDisplayId", "GPU_GetAdapterIdFromPhysicalGpu", "GPU_GetFullName"):
        assert "return (void *)&madeira_nv_%s;" % fn in qi, fn
        assert "return (void *)&NvAPI_%s;" % fn not in qi, fn
    for fn in ("Initialize", "GetAssociatedDisplayOutputId", "GPU_GetPCIIdentifiers", "EnumNvidiaDisplayHandle"):
        assert "madeira_nv_trace<&dxmt::NvAPI_%s, 0x" % fn in qi, fn
    for fn in ("D3D_SetLatencyMarker", "D3D_Sleep", "D3D11_BeginUAVOverlap", "D3D_SetSleepMode"):
        assert "return (void *)&NvAPI_%s;" % fn in qi, fn
    # GTA V Enhanced's frame-buffer queries resolve, the core count answers (and
    # keeps its trace status line). Each frame-buffer query is either direct or
    # traced; either way it resolves.
    framebuffer_traces = 0
    for case, fn in (("0x46fbeb03", "GPU_GetPhysicalFrameBufferSize"), ("0x5a04b644", "GPU_GetVirtualFrameBufferSize")):
        direct = "  case %s:\n    return (void *)&NvAPI_%s;" % (case, fn) in qi
        traced = "  case %s:\n    return (void *)&madeira_nv_trace<&dxmt::NvAPI_%s, %su>::call;" % (case, fn, case) in qi
        assert direct != traced, fn
        framebuffer_traces += int(traced)
    assert framebuffer_traces in (0, 2), "inconsistent framebuffer tracing"

    # Nine detailed wrappers and 21 other traced entry points (plus the two
    # frame-buffer queries when they are traced).
    detailed = re.findall(r"return \(void \*\)&(madeira_nv_\w+);", qi)
    traces = re.findall(r"madeira_nv_trace<&dxmt::(NvAPI_\w+), (0x[0-9a-fA-F]+)u>::call;", qi)
    assert len(set(detailed)) == len(detailed) == 9, detailed
    assert len({fn for fn, _ in traces}) == len(traces) == 21 + framebuffer_traces, traces
    assert "madeira_nv_trace<&dxmt::NvAPI_GPU_GetGpuCoreCount, 0x" in qi
    core = once[once.index("NvAPI_GPU_GetGpuCoreCount(NvPhysicalGpuHandle hPhysicalGpu, NvU32 *pCount) {"):]
    core = core[:core.index("\n}\n")]
    assert "*pCount = 16384;" in core and "NVAPI_NOT_SUPPORTED" not in core
    fb = once[once.index("madeira_nv_DISP_GetDisplayIdByDisplayName(const char"):]
    fb = fb[:fb.index("\n}\n")]
    assert "s == NVAPI_NVIDIA_DEVICE_NOT_FOUND && displayId && madeira_nv_is_primary_adapter_name(displayName)" in fb
    assert "*displayId = WMTGetPrimaryDisplayId();" in fb

    mingw = os.environ.get("MINGW")
    cxx = Path(mingw) / "arm64ec-w64-mingw32-clang++" if mingw else shutil.which("arm64ec-w64-mingw32-clang++")
    if not cxx or not Path(cxx).exists() or not (dxmt / "external/nvapi/nvapi.h").exists():
        print("note: no arm64ec llvm-mingw or dxmt/external/nvapi; compile step skipped")
    else:
        u = dxmt / "src/util"
        obj = t / "nvapi.o"
        subprocess.run([str(cxx), "-std=c++20", "-O2", "-c", "-o", str(obj), str(cpp),
                        "-I%s" % (dxmt / "include"), "-I%s" % (dxmt / "libs"), "-I%s" % u,
                        "-I%s" % (dxmt / "src/winemetal"), "-I%s" % (dxmt / "external/nvapi"),
                        "-I%s" % (dxmt / "src/nvapi"), "-I%s" % (dxmt / "src/d3d11"), "-I%s" % (dxmt / "src/dxgi"),
                        "-DNOMINMAX", "-D_WIN32_WINNT=0xa00", "-DDXMT_IOS=1", "-DDXMT_PAGE_SIZE=4096", "-fblocks",
                        "-Wno-microsoft-exception-spec", "-Wno-unknown-attributes"], check=True)
        data = obj.read_bytes()
        _, nsec, _, symptr, nsym, optsz, _ = struct.unpack_from("<HHIIIHH", data, 0)
        strtab = symptr + nsym * 18
        def name(i):
            raw = data[symptr + i * 18:symptr + i * 18 + 8]
            if raw[:4] == b"\0\0\0\0":
                o = struct.unpack_from("<I", raw, 4)[0]
                return data[strtab + o:data.index(b"\0", strtab + o)].decode()
            return raw.rstrip(b"\0").decode()
        thunked = set()
        for i in range(nsec):
            sname, _, _, size, ptr = struct.unpack_from("<8sIIII", data, 20 + optsz + i * 40)
            if sname.rstrip(b"\0").startswith(b".hybmp"):
                for k in range(0, size, 12):
                    a, b, kind = struct.unpack_from("<III", data, ptr + k)
                    if kind == 1:
                        thunked.add(name(a))
        # A count alone would allow a missing thunk and an unrelated extra
        # one to cancel out. In llvm-mingw's C++ symbols E ends the name and
        # the integer template argument encodes the decimal NVAPI query ID.
        wrappers = {s for s in thunked if "madeira_nv" in s}
        remaining = wrappers.copy()
        for fn, query in [(fn, None) for fn in detailed] + traces:
            hits = [s for s in remaining if fn + "E" in s and
                    (query is None or ("madeira_nv_trace" in s and
                                       re.search(r"L[a-z]" + str(int(query, 16)) + "E", s)))]
            assert len(hits) == 1, (fn, query, hits)
            remaining.remove(hits[0])
        assert not remaining, sorted(remaining)
        print(f"compiled for arm64ec: {len(wrappers)} wrappers with matching entry thunks")

print("PASS: NVAPI query trace via the Logger; adapter/display/driver entry points wrapped (per-frame ones direct); "
      "display-id fallback for the primary adapter name")
