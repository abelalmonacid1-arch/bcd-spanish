#!/usr/bin/env python3
"""IDXGIFactory7 in DXMT's factory and the opt-in source build of dxgi.dll
around it; no Wine runs.

Reads the committed dxgi_factory.cpp that tools/build-dxgi-dll.sh compiles,
build/src/dxmt-dxgi-src/src/dxgi/dxgi_factory.cpp (or
$DXMT_SRC/src/dxgi/dxgi_factory.cpp), and checks: the factory derives from
IDXGIFactory7 and answers it in QueryInterface, RegisterAdaptersChangedEvent /
UnregisterAdaptersChangedEvent exist and come last in the class, and
EnumAdapterByLuid looks the LUID up. Then the wiring: tools/build-dxgi-dll.sh
compares its exports with the committed dxgi.dll and ships dxgi-src.dll (never
dxgi.dll); a build step (mk/steps) runs it before nvapi64 and before the PE DLLs
are verified; WineProcessBridge.m links it in only for env.MADEIRA_DXGI_SRC = 1.
With an arm64ec llvm-mingw ($MINGW, or arm64ec-w64-mingw32-clang++ on PATH) it
also compiles the file.
"""
from pathlib import Path
import os, re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
dxmt = Path(os.environ.get("DXMT_SRC", root / "build/src/dxmt-dxgi-src"))
factory = dxmt / "src/dxgi/dxgi_factory.cpp"
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


if not factory.exists():
    print("note: %s not checked out (tools/src.sh dxmt-dxgi-src, or set DXMT_SRC); source checks skipped" % factory)
else:
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        cpp = factory
        src = cpp.read_text()
        check("factory derives from IDXGIFactory7", "class MTLDXGIFactory : public MTLDXGIObject<IDXGIFactory7> {" in src
              and "MTLDXGIObject<IDXGIFactory6>" not in src)
        qi = src[src.index("QueryInterface(REFIID riid"):]
        qi = qi[:qi.index("return E_NOINTERFACE;")]
        check("QueryInterface answers IDXGIFactory7 with this", "riid == __uuidof(IDXGIFactory7)" in qi
              and qi.index("riid == __uuidof(IDXGIFactory7)") < qi.index("*ppvObject = ref(this);"))
        check("RegisterAdaptersChangedEvent: S_OK and a nonzero cookie",
              re.search(r"RegisterAdaptersChangedEvent\(HANDLE hEvent,\s+DWORD \*pdwCookie\) override", src) is not None
              and "*pdwCookie = cookie;" in src
              and ("if (cookie == 0)" in src or re.search(r"do\s*\{[^}]*\+\+next_cookie;\s*\}\s*while \(cookie == 0\)", src)))
        check("UnregisterAdaptersChangedEvent present", "UnregisterAdaptersChangedEvent(DWORD dwCookie) override" in src)
        # The two IDXGIFactory7 methods are the last virtual functions declared, after
        # IDXGIFactory6's, so they take the vtable slots the interface defines.
        cls = src[src.index("class MTLDXGIFactory"):src.index("private:\n  UINT flags_;")]
        check("Factory7 methods declared after EnumAdapterByGpuPreference",
              cls.index("EnumAdapterByGpuPreference") < cls.index("RegisterAdaptersChangedEvent")
              < cls.index("UnregisterAdaptersChangedEvent"))
        lu = src[src.index("EnumAdapterByLuid(LUID luid"):]
        lu = lu[:lu.index("\n  }\n")]
        check("EnumAdapterByLuid matches GetAdapterLuid and creates the adapter",
              "GetAdapterLuid(device)" in lu and "CreateAdapter(device, this" in lu and "QueryInterface(iid, adapter)" in lu
              and "not implemented" not in lu)
        mingw = os.environ.get("MINGW")
        cxx = Path(mingw) / "arm64ec-w64-mingw32-clang++" if mingw else shutil.which("arm64ec-w64-mingw32-clang++")
        if not cxx or not Path(cxx).exists():
            print("note: no arm64ec llvm-mingw ($MINGW); compile step skipped")
        else:
            u, g = dxmt / "src/util", dxmt / "src/dxgi"
            r = subprocess.run([str(cxx), "-std=c++20", "-O2", "-c", "-o", str(t / "f.o"), str(cpp),
                                "-I%s" % g, "-I%s" % (dxmt / "src/dxmt"), "-I%s" % u, "-I%s" % (dxmt / "src/winemetal"),
                                "-I%s" % (dxmt / "src/airconv"), "-I%s" % (dxmt / "include"), "-I%s" % (dxmt / "libs"), "-I%s" % (root / "madeira-d3d12/src/pe"),
                                "-DNOMINMAX", "-D_WIN32_WINNT=0xa00", "-DDXMT_IOS=1", "-DDXMT_PAGE_SIZE=4096",
                                "-DMADEIRA_DXGI_SRC_REV=\"test\"", "-fblocks", "-Wno-microsoft-exception-spec"],
                               capture_output=True, text=True)
            check("dxgi_factory.cpp compiles for arm64ec", r.returncode == 0 and (t / "f.o").exists())
            if r.returncode:
                print(r.stderr[-2000:])

# --- the build script ---
sh = (root / "tools/build-dxgi-dll.sh").read_text()
check("build script compares its exports with the committed dxgi.dll",
      'exports "$SHIP/dxgi.dll" > "$OUT/exports.upstream"' in sh and 'diff "$OUT/exports.upstream" "$OUT/exports.built"' in sh)
check("build script checks the unpatched build against upstream's binary",
      '"$NM" --defined-only "$SHIP/dxgi.dll"' in sh and 'link_dll "$OUT/obj/dxgi_factory_plain.o"' in sh)
check("build script ships dxgi-src.dll and never overwrites dxgi.dll",
      'DEST="$SHIP/dxgi-src.dll"' in sh and not re.search(r'(cp|mv)[^\n]*"\$SHIP/dxgi\.dll"', sh))
check("build script failures are warnings that leave the bundle alone",
      "::warning::dxgi-src.dll NOT built" in sh and sh.index("fail()") < sh.index('mv -f "$DEST.tmp" "$DEST"'))

# --- the build ---
steps = sorted((root / "mk/steps").glob("*.sh"))
def step_of(cmd):
    return next((f.name for f in steps if cmd in f.read_text()), None)
b = step_of("bash tools/build-dxgi-dll.sh")
check("a build step builds dxgi-src.dll", b is not None)
if b is not None:
    check("it runs before nvapi64 derives its import lib and before the PE DLLs are verified",
          b < step_of("bash tools/build-dxmt-nvapi.sh") and b < step_of("bash build/verify-pe.sh"))

# --- the app ---
m = (root / "app/Madeira/WineProcessBridge.m").read_text()
blk = m[m.index('getenv("MADEIRA_DXGI_SRC")') - 200:]
blk = blk[:blk.index("upstream's dxgi.dll stays")]
check("WineProcessBridge links dxgi-src.dll as dxgi.dll only for MADEIRA_DXGI_SRC=1",
      "dxgiSrc && dxgiSrc[0] == '1'" in blk and '@"dxgi-src.dll"' in blk
      and 'stringByAppendingPathComponent:@"dxgi.dll"' in blk and "drive_c/windows/sysx64" in blk
      and "if (use_arm64ec) [dirs addObject:sys32Dir];" in blk)
check("the switch block comes after the farms are relinked from the bundle",
      m.index('{ "sysx64",  "arm64ec-windows" }') < m.index('getenv("MADEIRA_DXGI_SRC")'))
gi = (root / ".gitignore").read_text()
check(".gitignore keeps the built DLL out of git", "app/Madeira/arm64ec-windows/dxgi-src.dll" in gi and "build/dxmt-dxgi/" in gi)
cat = (root / "app/Madeira/ConfigCatalog.generated.swift").read_text()
check("catalog lists env.MADEIRA_DXGI_SRC, off by default",
      re.search(r'key: "env.MADEIRA_DXGI_SRC".*kind: \.bool, defaultValue: "0"', cat) is not None)

print("PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
