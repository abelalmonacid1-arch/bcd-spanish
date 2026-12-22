#!/bin/bash
# Portions copyright 2026 Russell Barton: code taken from https://github.com/thebcd69/bcd-games (pull request #46 by rbarton124)
# under GPL-3.0-or-later with the Madeira Converter Exception and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
# Modified by BCD 2026-12-22: the module's exports are checked against tools/xtajit-wow64.exports.
# Build FEX's aarch64 WOW64 module (libwow64fex.dll, shipped as
# app/Madeira/aarch64-windows/xtajit.dll -- the CPU backend wow64.dll loads for
# 32-bit x86 programs) from build/src/fex-xtajit-wow64 (the bcd/xtajit-wow64 branch
# of the FEX fork and of rpmalloc; build/pins.txt), and ship it. Options are
# build/fex-wow64/build.sh's (FEX_IOS_HOST_BUILD turns on the 32-bit guest
# window). Run from the repo root.
#
#  - patch-fex-ios-cpuid-classic.py: opt-in (MADEIRA_FEX_CPUID_CLASSIC=1): CPUID leaf 1
#    reports DE and PSE in EDX as real processors do (Burnout Paradise's CPU check).
#  - patch-fex-ios-cpuid-index.py: CPUID 0x80000002-4 indexed the per-CPU table
#    with the raw host CPU number; 32-bit Crysis died in strlen(0xfff68000)
#    inside Function_8000_0002h before its first frame (log 2026-09-30 11:57).
#  - patch-fex-ios-teb-tsd.py: the WinAPI shims' GetCurrentTEB() read x18,
#    which is 0 on some iOS threads (32-bit Crysis, TlsGetValue, log 12:25).
#  - patch-fex-ios-wow-threads-ctor.py: the failure-path safety net of the 32-bit start on
#    iOS 18 (builds 573/574: every 32-bit program died in BTCpuThreadInit on the module's
#    all-zero global thread map). The cause is fixed in build/ntdll-unix/virtual_ios.c
#    ([wow-cpu-pool], build 576: the module's constructors ran in its executable PE view, the
#    exports in its pool copy); this overlay only constructs the map when it still finds it
#    zero and logs [wow64-ctor] lines with its state, so the next iOS 18 log shows which of
#    the two happened. A map the static initialiser touched is never touched.
#  - patch-fex-ios-op82-alias.py (round 624): SecondaryALUOp had no case for 0x82, the 32-bit-only
#    alias of 0x80 (ADD/OR/AND/SUB/XOR r/m8, imm8): "Unknown ALU Op: 0x10..0x16" and c000001d in
#    Ubisoft's protection code (Ubisoft Connect, South Park, Assassin's Creed 2). Optional like the
#    guard: a drifted anchor only skips it. The ARM64EC module needs nothing (0x82 is invalid in 64-bit mode).
#  - patch-fex-ios-thread-init-nomem.py (round 630, A2 S3): a thread for which FEXCore's CreateThread returns
#    NULL (the emulator's window full: the 32-bit Steam client on a 63 GB map) ends alone with STATUS_NO_MEMORY
#    instead of dereferencing it and ending the whole process. Optional like the guard.
#  - patch-fex-ios-moffs-rip.py (round 630, O3 S9): opt-in (MADEIRA_FEX_MOFFS_RIP=1): MOV moffs (A0-A3) records its
#    guest RIP, so an inline self-modifying store of that form resumes at itself (Unreal Gold's fire textures).
set -eu
R="$(pwd)"
MINGW="${MINGW:-$R/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin}"
export PATH="$MINGW:$PATH"
SRC="$(tools/src.sh fex-xtajit-wow64)"
B="${FEX_WOW64_BUILD:-$R/build/obj/fex-xtajit-wow64}"
SHIP="$R/app/Madeira/aarch64-windows/xtajit.dll"
# Modified by BCD 2026-12-16. Honour the selected number of compile workers.
JOBS="${JOBS:-$(sysctl -n hw.ncpu 2>/dev/null || nproc)}"

mkdir -p "$(dirname "$B")"

cmake -S "$SRC" -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_TOOLCHAIN_FILE="$SRC/Data/CMake/toolchain_mingw.cmake" \
    -DMINGW_TRIPLE=aarch64-w64-mingw32 \
    -DFEX_IOS_HOST_BUILD=ON -DCMAKE_C_FLAGS=-DFEX_IOS_HOST \
    -DCMAKE_CXX_FLAGS=-DFEX_IOS_HOST -DCMAKE_ASM_FLAGS=-DFEX_IOS_HOST \
    -DENABLE_LTO=OFF -DENABLE_ASSERTIONS=OFF -DENABLE_JEMALLOC_GLIBC_ALLOC=OFF \
    -DBUILD_TESTING=OFF -DBUILD_FEXCONFIG=OFF -DENABLE_CCACHE=OFF -DBUILD_THUNKS=OFF \
    -DTUNE_ARCH=generic -DTUNE_CPU=none \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 > "$B.cfg.log" 2>&1 \
    || { tail -30 "$B.cfg.log"; exit 1; }
cmake --build "$B" --target wow64fex -j"$JOBS" > "$B.build.log" 2>&1 \
    || { grep -m 20 "error" "$B.build.log"; exit 1; }

"$MINGW/llvm-readobj" --coff-exports "$B/Bin/libwow64fex.dll" | awk '$1 == "Name:" { print $2 }' | sort > "$B.new-exports"
# The exports wow64.dll and the app expect (tools/xtajit-wow64.exports, the list of the module BCD 0.1.1023 shipped).
if ! diff "$R/tools/xtajit-wow64.exports" "$B.new-exports"; then
    echo "::error::the rebuilt WOW64 module's exports differ from tools/xtajit-wow64.exports"
    exit 1
fi
cp "$B/Bin/libwow64fex.dll" "$SHIP"
echo "::notice::xtajit.dll (WOW64) built from FEX $(git -C "$SRC" rev-parse --short HEAD) with the CPUID index wrap, the TSD-slot TEB for the WinAPI shims, the thread-map guard and the 0x82 alias, and shipped"
