#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Modified by BCD 2026-12-22: one ARM64EC build from the fork's source (formerly an x64 build and build/wine12/native_dxc.py).
# dxcompiler.dll for 64-bit Windows programs: Microsoft's open-source DirectX Shader Compiler (DXC), built from source for ARM64EC and
# shipped as app/Madeira/arm64ec-windows/dxcompiler-optin.dll, which a session links as dxcompiler.dll only for a game whose file says
# env.MADEIRA_OPTIN_DLLS = dxcompiler (app/Madeira/WineProcessBridge.m). Round 663, item 7c.
#
# Why: wgpu (the Rust graphics library of skate. 2 PC port and other ports) compiles its Direct3D 12 shaders at run time. Without a
# dxcompiler.dll it falls back to FXC (d3dcompiler_47.dll, Wine's vkd3d-shader), whose HLSL compiler has no Shader Model 5.1 resource
# arrays, and naga declares one in every shader that samples a texture (its 2048-entry sampler heap): E5017, Send Log JQ0202. With a
# dxcompiler.dll on the search path, wgpu 30 (Dx12Compiler::Auto) compiles to DXIL instead, which madeira-d3d12 converts with Apple's
# Metal Shader Converter like every other DXIL game. No dxil.dll is needed (DXC >= 1.8.2502 hashes its output itself).
#
# Source: build/src/dxc-arm64ec (build/pins.txt, tools/src.sh): DirectXShaderCompiler (University of Illinois/NCSA licence) v1.9.2609
# (commit 01b62ad4) with BCD's two commits, the MinGW-w64 port (Raed Rizqie, DXC pull request #8265) and LLVM's generic host query on
# ARM64EC; its DirectX-Headers (MIT), SPIRV-Headers and SPIRV-Tools (Apache-2.0) submodules only because the macOS configure of the two
# host tablegen tools asks for them (nothing of them is built or shipped). The C++ runtime of llvm-mingw (libc++, libunwind: Apache-2.0
# with LLVM exception; MinGW-w64 runtime) is linked in. See build/dxc-win/BCD-SOURCE.txt.
#
#   MINGW=<llvm-mingw bin dir>   default <repo>/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin
#   SHIP_DIR=<dir>               default <repo>/app/Madeira/arm64ec-windows (dxcompiler-optin.dll goes there)
#   WORK=<dir>                   default <repo>/build/obj/dxc (host tools, ARM64EC build)
#   JOBS=<n>                     compile jobs, at most 10 (default 6)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MINGW="${MINGW:-$ROOT/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin}"
SHIP_DIR="${SHIP_DIR:-$ROOT/app/Madeira/arm64ec-windows}"
WORK="${WORK:-$ROOT/build/obj/dxc}"
JOBS="${JOBS:-6}"
[ "$JOBS" -le 10 ] || JOBS=10
SRC="$("$ROOT/tools/src.sh" dxc-arm64ec)"
mkdir -p "$WORK"

COMMON=(-G Ninja -C "$SRC/cmake/caches/PredefinedParams.cmake" -DCMAKE_BUILD_TYPE=Release
        -DHLSL_INCLUDE_TESTS=OFF -DENABLE_SPIRV_CODEGEN=OFF -DSPIRV_BUILD_TESTS=OFF -DLLVM_INCLUDE_TESTS=OFF -DCLANG_INCLUDE_TESTS=OFF
        -DLLVM_BUILD_TESTS=OFF -DLLVM_APPEND_VC_REV=OFF -DLLVM_ENABLE_ASSERTIONS=OFF -DHLSL_BUILD_DXILCONV=OFF)

# 1. The two tablegen tools for the Mac itself (the cross build runs them).
cmake -S "$SRC" -B "$WORK/host" "${COMMON[@]}" -DCMAKE_C_COMPILER=/usr/bin/clang -DCMAKE_CXX_COMPILER=/usr/bin/clang++ \
    > "$WORK/host-configure.log" 2>&1 || { tail -30 "$WORK/host-configure.log"; exit 1; }
ninja -C "$WORK/host" -j"$JOBS" llvm-tblgen clang-tblgen > "$WORK/host-build.log" 2>&1 || { tail -30 "$WORK/host-build.log"; exit 1; }

# 2. dxcompiler.dll for ARM64EC: no SPIR-V, no tests, no DXBC converter; the C++ runtime linked in. -ffile-prefix-map: the compiler's
# __FILE__ strings name the source files as dxc/... and build/..., not with the absolute paths of the machine that built the DLL.
# --no-insert-timestamp keeps the COFF header and CodeView record stable across builds.
FLAGS="-ffile-prefix-map=$WORK=build -ffile-prefix-map=$SRC=dxc -ffile-prefix-map=$(dirname "$MINGW")=toolchain"
MINGW_BIN="$MINGW" PATH="$MINGW:$PATH" cmake -S "$SRC" -B "$WORK/ec" "${COMMON[@]}" \
    -DCMAKE_TOOLCHAIN_FILE="$ROOT/build/dxc-win/mingw-arm64ec.cmake" \
    -DLLVM_TABLEGEN="$WORK/host/bin/llvm-tblgen" -DCLANG_TABLEGEN="$WORK/host/bin/clang-tblgen" \
    -DCMAKE_C_FLAGS="$FLAGS" -DCMAKE_CXX_FLAGS="$FLAGS" \
    -DCMAKE_SHARED_LINKER_FLAGS="-static -Wl,--gc-sections,--no-insert-timestamp" \
    > "$WORK/ec-configure.log" 2>&1 || { tail -30 "$WORK/ec-configure.log"; exit 1; }
MINGW_BIN="$MINGW" PATH="$MINGW:$PATH" ninja -C "$WORK/ec" -j"$JOBS" dxcompiler > "$WORK/ec-build.log" 2>&1 \
    || { tail -30 "$WORK/ec-build.log"; exit 1; }
"$MINGW/arm64ec-w64-mingw32-strip" -o "$WORK/dxcompiler.dll" "$WORK/ec/bin/dxcompiler.dll"

# 3. The checks: what tools/check-dxcompiler-shipped.py asks of the DLL, ARM64EC code with x64 entry thunks, no linker timestamp.
python3 - "$ROOT" "$WORK/dxcompiler.dll" <<'PY'
import runpy, sys
from pathlib import Path
root, dll = Path(sys.argv[1]), Path(sys.argv[2])
errors = runpy.run_path(str(root / 'tools/check-dxcompiler-shipped.py'))['problems'](dll)
if errors:
    sys.exit('build-dxcompiler: invalid DXC: ' + ', '.join(errors))
arch = runpy.run_path(str(root / 'tools/audit-wine12-imports.py'))['PE'](dll).arch
code = arch.get('code_map_bytes', {})
if not (arch['kind'] == 'ARM64EC+x64' and code.get('ARM64EC', 0) > 10 * 1024**2 and 0 < code.get('x64', 0) < code['ARM64EC'] // 100):
    sys.exit('build-dxcompiler: expected DXC with ARM64EC code and x64 entry thunks, got %r' % arch)
with dll.open('rb') as f:
    f.seek(60)
    f.seek(int.from_bytes(f.read(4), 'little') + 8)
    if f.read(4) != bytes(4):
        sys.exit('build-dxcompiler: unexpected linker timestamp')
PY

mkdir -p "$SHIP_DIR"
cp "$WORK/dxcompiler.dll" "$SHIP_DIR/dxcompiler-optin.dll.tmp"
mv "$SHIP_DIR/dxcompiler-optin.dll.tmp" "$SHIP_DIR/dxcompiler-optin.dll"
echo "::notice::ARM64EC dxcompiler-optin.dll shipped ($(wc -c < "$SHIP_DIR/dxcompiler-optin.dll" | tr -d ' ') bytes, DXC from $(git -C "$SRC" rev-parse --short HEAD))"
