#!/bin/bash
# Portions copyright 2026 Russell Barton: code taken from https://github.com/thebcd69/bcd-games (pull request #46 by rbarton124)
# under GPL-3.0-or-later with the Madeira Converter Exception and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
# Build the ARM64EC FEX module (libarm64ecfex.dll) from build/src/fex-xtajit64
# (the bcd/xtajit64 branch of the FEX fork and of rpmalloc; build/pins.txt)
# and ship it as xtajit64.dll (and a copy as xtajit64-avx.dll, which
# WineProcessBridge.m links in when a game turns AVX on; the AVX patch is
# itself gated on MADEIRA_FEX_AVX=1). Since build 231 this replaces upstream's
# committed module: without the map-notification fix a thread that loads a
# DLL from translated code waits on itself (God of War).
#
# build/fex-arm64ec/build.sh does not record everything the committed DLL was
# built with; the options below reproduce it. FEX_IOS_HOST must reach the
# ASSEMBLER too: Module.S holds the iOS transition code (TEB from TPIDR, not
# x18; the FFS bypass). Builds 138-148 missed CMAKE_ASM_FLAGS, got the stock
# ExitToX64 (`str x30,[sp,#-8]!`, sp off 16-byte alignment) and every x64 DLL
# entry point crashed -- with section sizes identical, so sizes prove nothing.
# Run from the repo root.
set -eu
R="$(pwd)"
MINGW="${MINGW:-$R/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin}"
export PATH="$MINGW:$PATH"
SRC="$(tools/src.sh fex-xtajit64)"
B="${FEX_ARM64EC_BUILD:-$R/build/obj/fex-xtajit64}"
SHIP="$R/app/Madeira/arm64ec-windows/xtajit64.dll"
AVX="$R/app/Madeira/arm64ec-windows/xtajit64-avx.dll"
# Modified by BCD 2026-12-16. Respect a caller's build concurrency limit.
JOBS="${JOBS:-$(sysctl -n hw.ncpu 2>/dev/null || nproc)}"

# TUNE_CPU: FEX's default "native" probes /proc/cpuinfo through a script that
# needs pkg_resources; on a Linux x86 host it settles on cortex-a78, which is
# what reproduces the committed module, and on the macOS runner it aborts the
# configure. Name it outright.
# Always (re)configure: a cached tree from before the ASM flag would keep it.
# FEX_MTUNE (optional, default empty): optional -mtune=<core> scheduling on top of TUNE_CPU=cortex-a78.
mkdir -p "$(dirname "$B")"
FEX_MTUNE="${FEX_MTUNE:-}"
TUNE_FLAGS="${FEX_MTUNE:+ -mtune=$FEX_MTUNE}"
{
    cmake -S "$SRC" -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_TOOLCHAIN_FILE="$SRC/Data/CMake/toolchain_mingw.cmake" \
        -DMINGW_TRIPLE=arm64ec-w64-mingw32 -DTUNE_CPU=cortex-a78 \
        -DFEX_IOS_HOST_BUILD=ON \
        -DCMAKE_C_FLAGS="-DFEX_IOS_HOST=1$TUNE_FLAGS" -DCMAKE_CXX_FLAGS="-DFEX_IOS_HOST=1$TUNE_FLAGS" \
        -DCMAKE_ASM_FLAGS=-DFEX_IOS_HOST=1 \
        -DENABLE_LTO=OFF -DENABLE_FEX_ALLOCATOR=ON -DENABLE_JEMALLOC_GLIBC_ALLOC=ON \
        -DBUILD_FEXCONFIG=OFF -DENABLE_CCACHE=OFF -DBUILD_TESTING=OFF -DBUILD_THUNKS=OFF \
        -DENABLE_ASSERTIONS=OFF -DCMAKE_DISABLE_FIND_PACKAGE_fmt=ON > "$B.cfg.log" 2>&1 \
        || { tail -30 "$B.cfg.log"; exit 1; }
}

build() {
    cmake --build "$B" --target arm64ecfex -j"$JOBS" > "$B.build.log" 2>&1 \
        || { grep -m 20 "error" "$B.build.log"; exit 1; }
}

build
cp "$B/Bin/libarm64ecfex.dll" "$SHIP"
cp "$B/Bin/libarm64ecfex.dll" "$AVX"
echo "::notice::xtajit64.dll (and xtajit64-avx.dll) built from FEX $(git -C "$SRC" rev-parse --short HEAD) with the map-notification and IntervalsLock self-deadlock fixes, IRCapRIP out of the game's TLS, the TSD-slot TEB for the WinAPI shims, the CPUID index wrap, and the MADEIRA_FEX_AVX opt-in, and shipped"
