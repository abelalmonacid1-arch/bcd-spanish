#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# Portions copyright 2026 intraducine: code taken from https://github.com/willfaust/Madeira (pull request #476, tools/build/prepare-graphics.sh)
# under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
#
# Build Mesa's KosmicKrisp (Vulkan 1.4 on Metal 4) for iOS arm64 -> app/Madeira/gl/libvulkan_kosmickrisp.dylib, with its
# licence at app/Madeira/licenses/KosmicKrisp-Mesa-license.rst. A game uses it only when its own file says
# `vulkan = kosmickrisp` (docs/VULKAN.md); the library needs iOS 26 and a GPU of the Metal 4 family.
#
# This is BCD's driver of Madeira's recipe (build-kosmickrisp.sh), which does the compiling. The Mesa source is build/src/mesa-kosmickrisp:
# Mesa at commit b39d173c (26.3.0-devel) with the Playport authors' 31 changes and BCD's (geometry shaders, transform feedback, the
# driver's shader cache, the iOS presentation fixes), from the bcd/kosmickrisp-playport branch of ssig33/bcd-mesa. What it adds: the
# three things Mesa's OpenCL kernel compiler (mesa_clc) needs on the build machine and Homebrew does not give ready-made are built
# from pinned sources: SPIRV-Tools and SPIRV-LLVM-Translator (the one for LLVM 22). Sources: build/pins.txt (tools/src.sh). The
# Python tools are toolchains/mesa-venv, shared with build.sh (OSMesa). Modified by BCD 2026-12-22.
#
# Build machine: Xcode with the iPhoneOS 26 SDK, cmake, ninja, git, python3, and LLVM 22 with its clang libraries and opencl-c.h
# (Homebrew's `llvm@22`; KK_LLVM_CONFIG names its llvm-config).
#
# Usage: build/mesa-ios/build-kosmickrisp-bcd.sh          (env: KK_LLVM_CONFIG, KK_WORK, JOBS)
set -eu
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HERE="$R/build/mesa-ios"
VENV="${MESA_VENV:-$R/toolchains/mesa-venv}"
OUT="$R/app/Madeira/gl"
# madeira-bcd (U6 counter-review L6): at most 4 jobs unless JOBS says otherwise; the step runs inside BCD's whole build on an 8-core
# build machine, and the host libraries take about 17 minutes with 6.
JOBS="${JOBS:-$(n=$(sysctl -n hw.ncpu 2>/dev/null || echo 4); [ "$n" -lt 4 ] && echo "$n" || echo 4)}"
export JOBS
WORK="${KK_WORK:-$R/build/obj/mesa-kosmickrisp}"

# The machine's LLVM; SPIRV-LLVM-Translator is built against one LLVM major version, and the pinned one is for LLVM 22.
LLVM_CONFIG="${KK_LLVM_CONFIG:-}"
if [ -z "$LLVM_CONFIG" ]; then
    if command -v brew >/dev/null 2>&1 && [ -x "$(brew --prefix llvm@22 2>/dev/null)/bin/llvm-config" ]; then
        LLVM_CONFIG="$(brew --prefix llvm@22)/bin/llvm-config"
    else
        LLVM_CONFIG="$(command -v llvm-config || true)"
    fi
fi
[ -n "$LLVM_CONFIG" ] && [ -x "$LLVM_CONFIG" ] || { echo "llvm-config not found: install Homebrew's llvm@22 or set KK_LLVM_CONFIG" >&2; exit 1; }
LLVM_PREFIX="$("$LLVM_CONFIG" --prefix)"
LLVM_MAJOR="$("$LLVM_CONFIG" --version | cut -d. -f1)"
[ "$LLVM_MAJOR" = 22 ] || { echo "LLVM $LLVM_MAJOR ($LLVM_CONFIG): the pinned SPIRV-LLVM-Translator is for LLVM 22" >&2; exit 1; }
[ -f "$LLVM_PREFIX/lib/cmake/llvm/LLVMConfig.cmake" ] || { echo "$LLVM_PREFIX has no LLVM cmake files (lib/cmake/llvm)" >&2; exit 1; }

# Python tools (meson >= 1.9.1, mako, pyyaml, packaging, ninja), as build.sh makes them.
if [ ! -x "$VENV/bin/meson" ] || [ ! -x "$VENV/bin/ninja" ]; then
    echo "Python build tools not found at $VENV; creating it"
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install -q meson==1.12.1 mako==1.4.3 pyyaml==6.0.4 packaging==26.4 ninja==1.13.2
fi
export PATH="$VENV/bin:$PATH"

# Host libraries of mesa_clc.
HOST="$WORK/host-llvm-$LLVM_MAJOR"
mkdir -p "$HOST"
if [ ! -f "$HOST/lib/pkgconfig/SPIRV-Tools.pc" ]; then
    cmake -S "$("$R/tools/src.sh" spirv-tools)" -B "$HOST/build-spirv-tools" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$HOST" \
        -DSPIRV-Headers_SOURCE_DIR="$("$R/tools/src.sh" spirv-headers-tools)" \
        -DSPIRV_SKIP_TESTS=ON -DSPIRV_SKIP_EXECUTABLES=ON -DSPIRV_WERROR=OFF
    cmake --build "$HOST/build-spirv-tools" --parallel "$JOBS"
    cmake --install "$HOST/build-spirv-tools"
fi
if [ ! -f "$HOST/lib/pkgconfig/LLVMSPIRVLib.pc" ]; then
    TRANSLATOR="$("$R/tools/src.sh" spirv-llvm-translator)"
    # The translator names the SPIRV-Headers revision it is written against; the pin must be that one.
    TRANSLATOR_HEADERS="$("$R/tools/src.sh" spirv-headers-translator)"
    [ "$(tr -d '[:space:]' < "$TRANSLATOR/spirv-headers-tag.conf")" = "$(git -C "$TRANSLATOR_HEADERS" rev-parse HEAD)" ] \
        || { echo "spirv-headers-translator is not the SPIRV-Headers revision $TRANSLATOR/spirv-headers-tag.conf names" >&2; exit 1; }
    cmake -S "$TRANSLATOR" -B "$HOST/build-translator" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$HOST" \
        -DLLVM_DIR="$LLVM_PREFIX/lib/cmake/llvm" -DBUILD_SHARED_LIBS=ON -DLLVM_SPIRV_INCLUDE_TESTS=OFF \
        -DLLVM_EXTERNAL_SPIRV_HEADERS_SOURCE_DIR="$TRANSLATOR_HEADERS"
    cmake --build "$HOST/build-translator" --parallel "$JOBS"
    cmake --install "$HOST/build-translator"
fi

export KK_LLVM_CONFIG="$LLVM_CONFIG"
export KK_HOST_PKG_CONFIG_PATH="$HOST/lib/pkgconfig:$HOST/share/pkgconfig"
export KK_OUT="$OUT"
export KK_WORK="$WORK"
export KK_SHADER_CACHE="${KK_SHADER_CACHE:-enabled}"
SRC="$("$R/tools/src.sh" mesa-kosmickrisp)"
export KK_MESA_SRC="$SRC"
mkdir -p "$KK_WORK" "$OUT" "$R/app/Madeira/licenses"
bash "$HERE/build-kosmickrisp.sh"

# What the bundle gets besides the library: Mesa's licence text of this very source, and what the library was built from.
LIB="$OUT/libvulkan_kosmickrisp.dylib"
cp "$SRC/docs/license.rst" "$R/app/Madeira/licenses/KosmicKrisp-Mesa-license.rst"
printf 'bcd-mesa-%s profile=playport llvm=%s\n' "$(git -C "$SRC" rev-parse HEAD)" "$("$LLVM_CONFIG" --version)" \
    > "$OUT/libvulkan_kosmickrisp.version"

# The library must be what the app expects: arm64 for iOS 26.0, and usable as the process's Vulkan library without a loader.
archs="$(xcrun lipo -archs "$LIB")"
[ "$archs" = arm64 ] || { echo "$LIB is '$archs', not arm64" >&2; exit 1; }
minos="$(xcrun vtool -show-build "$LIB" | awk '$1 == "minos" {print $2}')"
[ "$minos" = 26.0 ] || { echo "$LIB has minos '$minos', not 26.0" >&2; exit 1; }
for symbol in _vkGetInstanceProcAddr _vkGetDeviceProcAddr; do
    xcrun nm -gU "$LIB" | grep -q " T $symbol\$" || { echo "$LIB does not export $symbol" >&2; exit 1; }
done
if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$LIB"; fi
ls -l "$OUT/libvulkan_kosmickrisp.dylib" "$OUT/libvulkan_kosmickrisp.version" "$R/app/Madeira/licenses/KosmicKrisp-Mesa-license.rst"
