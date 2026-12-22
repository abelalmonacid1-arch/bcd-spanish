#!/usr/bin/env python3
"""SwapDeviceContextState in the dxmt-d3d11-src worktree (build/pins.txt) and
the opt-in source build of DXMT's 64-bit d3d11.dll around it; no Wine runs.

Reads the worktree's src/d3d11 and checks: IMPLEMENT_ME is gone from the
method, the one-time "[d3d11] madeira-bcd: SwapDeviceContextState in use" line
is in, and the state object holds a D3D11ContextState. Then the wiring:
tools/build-d3d11-dll.sh compares its exports and imported DLLs with the
committed d3d11.dll, checks the marker and ships d3d11-src.dll (never
d3d11.dll); a build step (mk/steps) runs it before the PE DLLs are verified; WineProcessBridge.m
links it in only for env.MADEIRA_D3D11_SRC = 1; the catalog lists the switch,
off by default.
"""
from pathlib import Path
import os, re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
variant = Path(subprocess.run([str(root / "tools/src.sh"), "dxmt-d3d11-src"], check=True,
                              capture_output=True, text=True).stdout.strip())
d3d11 = variant / "src/d3d11"
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


src = (d3d11 / "d3d11_context_impl.cpp").read_text()
body = src[src.index("SwapDeviceContextState(ID3DDeviceContextState *pState"):]
body = body[:body.index("\n  }\n")]
check("SwapDeviceContextState no longer IMPLEMENT_ME", "IMPLEMENT_ME" not in body and "state_ = std::move(next->state);" in body)
check("first swap logs the marker line once",
      'Logger::info("[d3d11] madeira-bcd: SwapDeviceContextState in use (context state swap)")' in body
      and "std::exchange(s_swapNoted, true)" in body)
check("state object holds a D3D11ContextState", "D3D11ContextState state;" in (d3d11 / "d3d11_context_state.hpp").read_text())

# --- the build script ---
sh = (root / "tools/build-d3d11-dll.sh").read_text()
check("build script compares exports and imported DLLs with the committed d3d11.dll",
      'exports "$SHIP/d3d11.dll" > "$OUT/exports.upstream"' in sh and 'diff "$OUT/exports.upstream" "$OUT/exports.built"' in sh
      and 'diff "$OUT/imports.upstream" "$OUT/imports.built"' in sh)
check("build script greps the patch marker in the result",
      'MARK="madeira-bcd: SwapDeviceContextState in use"' in sh and 'grep -aqF "$MARK" "$OUT/d3d11.dll"' in sh)
check("build script checks the unpatched build against upstream's binary",
      'link_dll "$OUT/plain/d3d11.dll"' in sh and 'comm -12 "$OUT/plain/nm.upstream" "$OUT/plain/nm.built"' in sh)
check("build script ships d3d11-src.dll and never overwrites d3d11.dll",
      'DEST="$SHIP/d3d11-src.dll"' in sh and not re.search(r'(cp|mv)[^\n]*"\$SHIP/d3d11\.dll"', sh))
check("build script failures are warnings that leave the bundle alone",
      "::warning::d3d11-src.dll NOT built" in sh and sh.index("fail()") < sh.index('mv -f "$DEST.tmp" "$DEST"'))

# --- the build ---
steps = sorted((root / "mk/steps").glob("*.sh"))
step = next((f for f in steps if "bash tools/build-d3d11-dll.sh" in f.read_text()), None)
check("a build step builds d3d11-src.dll", step is not None)
if step is not None:
    check("it runs before the shipped PE DLLs are verified",
          step.name < next(f.name for f in steps if "bash build/verify-pe.sh" in f.read_text()))
    check("it declares d3d11-src.dll as its output", "# outputs: app/Madeira/arm64ec-windows/d3d11-src.dll" in step.read_text())

# --- the app ---
m = (root / "app/Madeira/WineProcessBridge.m").read_text()
blk = m[m.index('getenv("MADEIRA_D3D11_SRC")') - 200:]
blk = blk[:blk.index("upstream's d3d11.dll stays")]
check("WineProcessBridge links d3d11-src.dll as d3d11.dll only for MADEIRA_D3D11_SRC=1",
      "d3d11Src && d3d11Src[0] == '1'" in blk and '@"d3d11-src.dll"' in blk
      and 'stringByAppendingPathComponent:@"d3d11.dll"' in blk and "drive_c/windows/sysx64" in blk
      and "if (use_arm64ec) [dirs addObject:sys32Dir];" in blk)
check("the switch block comes after the farms are relinked from the bundle",
      m.index('{ "sysx64",  "arm64ec-windows" }') < m.index('getenv("MADEIRA_D3D11_SRC")'))
gi = (root / ".gitignore").read_text()
check(".gitignore keeps the built DLL out of git", "app/Madeira/arm64ec-windows/d3d11-src.dll" in gi and "build/dxmt-d3d11/" in gi)
cat = (root / "app/Madeira/ConfigCatalog.generated.swift").read_text()
check("catalog lists env.MADEIRA_D3D11_SRC, off by default",
      re.search(r'key: "env.MADEIRA_D3D11_SRC".*kind: \.bool, defaultValue: "0"', cat) is not None)

print("PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
