#!/bin/bash
# Copyright 2026 125hz and intraducine. This file was taken from https://github.com/willfaust/Madeira (pull request #462; the profile
# switch from branch playport/kosmickrisp, commit 07471e3) under GPL-3.0-or-later and modified for BCD in November 2026.
# See THIRD-PARTY-NOTICES.md.
# GPL-3.0-or-later WITH the Madeira Converter Exception, version 1.
# Build Mesa's KosmicKrisp Vulkan driver (Vulkan 1.4 on Metal 4, src/kosmickrisp)
# for iOS arm64 -> libvulkan_kosmickrisp.dylib. See docs/KOSMICKRISP.md.
#
# Two steps, because KosmicKrisp (like every Mesa driver with OpenCL C helper
# kernels) needs three compilers that run on the BUILD machine:
#   mesa_clc      OpenCL C -> SPIR-V (clang + SPIRV-LLVM-Translator + SPIRV-Tools)
#   vtn_bindgen2  SPIR-V -> C bindings for the kernels
#   kk_clc        SPIR-V -> precompiled MSL for KosmicKrisp's internal kernels
# Step 1 builds them natively (Linux or macOS), step 2 cross-compiles the
# driver with -Dmesa-clc=system -Dprecomp-compiler=system.
#
# Source: KK_MESA_SRC, the Mesa tree with BCD's KosmicKrisp changes committed (build-kosmickrisp-bcd.sh passes build/src/mesa-kosmickrisp).
# Modified by BCD 2026-12-22.
#
# Build-machine needs: meson >= 1.9.1, ninja, python3 with mako/pyyaml/packaging,
# LLVM 21 with clang development files (libclang-cpp + headers + the clang
# resource dir with opencl-c.h), SPIRV-LLVM-Translator 21 and SPIRV-Tools as
# pkg-config packages LLVMSPIRVLib and SPIRV-Tools. Point KK_LLVM_CONFIG at
# llvm-config and KK_HOST_PKG_CONFIG_PATH at the .pc files if they are not the
# system ones. iOS side: the iPhoneOS 26.x SDK (Metal 4 headers) through xcrun.
set -eu
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HERE="$R/build/mesa-ios"
WORK="${KK_WORK:-$HOME/.cache/mesa-kk}"
SRC="${KK_MESA_SRC:?KK_MESA_SRC names the Mesa source}"
NATIVE="$WORK/build-native"
TOOLS="$WORK/host-tools"
B="$WORK/build-ios"
OUT="${KK_OUT:-$WORK/out}"
LLVM_CONFIG="${KK_LLVM_CONFIG:-llvm-config}"
SDK="$(xcrun --sdk iphoneos --show-sdk-path)"

[ -f "$SRC/src/kosmickrisp/meson.build" ] || { echo "Mesa >= 25.3 source not found at $SRC" >&2; exit 1; }

# Step 1: build-machine compilers.
if [ ! -x "$TOOLS/bin/kk_clc" ]; then
    mkdir -p "$WORK"
    printf "[binaries]\nllvm-config = '%s'\n" "$(command -v "$LLVM_CONFIG")" > "$WORK/native-llvm.ini.new"
    if cmp -s "$WORK/native-llvm.ini.new" "$WORK/native-llvm.ini"; then rm "$WORK/native-llvm.ini.new"
    else mv "$WORK/native-llvm.ini.new" "$WORK/native-llvm.ini"; fi
    if [ ! -f "$NATIVE/build.ninja" ]; then
        PKG_CONFIG_PATH="${KK_HOST_PKG_CONFIG_PATH:-${PKG_CONFIG_PATH:-}}" \
        meson setup "$NATIVE" "$SRC" --native-file "$WORK/native-llvm.ini" \
            --buildtype=release --prefix="$TOOLS" \
            -Dplatforms= -Dgallium-drivers= -Dvulkan-drivers=kosmickrisp \
            -Dopengl=false -Dgles1=disabled -Dgles2=disabled -Dglx=disabled -Degl=disabled -Dgbm=disabled \
            -Dllvm=enabled -Dshared-llvm=enabled \
            -Dmesa-clc=enabled -Dprecomp-compiler=enabled \
            -Dinstall-mesa-clc=true -Dinstall-precomp-compiler=true -Dmesa-clc-bundle-headers=enabled \
            -Dzstd=disabled -Dxmlconfig=disabled -Dexpat=disabled -Dvalgrind=disabled \
            -Dlibunwind=disabled -Dlmsensors=disabled -Dbuild-tests=false -Dvideo-codecs=
    fi
    ninja ${JOBS:+-j "$JOBS"} -C "$NATIVE" src/compiler/clc/mesa_clc src/compiler/spirv/vtn_bindgen2 src/kosmickrisp/clc/kk_clc
    mkdir -p "$TOOLS/bin"
    cp "$NATIVE/src/compiler/clc/mesa_clc" "$NATIVE/src/compiler/spirv/vtn_bindgen2" \
       "$NATIVE/src/kosmickrisp/clc/kk_clc" "$TOOLS/bin/"
fi

# Step 2: the driver for iOS.
mkdir -p "$B"
# Machine files are replaced only when they change, so ninja does not reconfigure.
sed "s|@SDK@|$SDK|g" "$HERE/kosmickrisp-ios-arm64.cross" > "$B/ios-arm64.cross.new"
printf "[binaries]\nmesa_clc = '%s'\nvtn_bindgen2 = '%s'\nkk_clc = '%s'\n" \
    "$TOOLS/bin/mesa_clc" "$TOOLS/bin/vtn_bindgen2" "$TOOLS/bin/kk_clc" > "$B/native-tools.ini.new"
for f in ios-arm64.cross native-tools.ini; do
    if cmp -s "$B/$f.new" "$B/$f"; then rm "$B/$f.new"; else mv "$B/$f.new" "$B/$f"; fi
done

if [ ! -f "$B/build.ninja" ]; then
    meson setup "$B" "$SRC" --cross-file "$B/ios-arm64.cross" --native-file "$B/native-tools.ini" \
        --buildtype=release -Db_ndebug=true --default-library=shared \
        -Dplatforms=macos \
        -Dvulkan-drivers=kosmickrisp -Dgallium-drivers= \
        -Dopengl=false -Dgles1=disabled -Dgles2=disabled \
        -Dglx=disabled -Degl=disabled -Dgbm=disabled \
        -Dllvm=disabled -Dmesa-clc=system -Dprecomp-compiler=system \
        -Dshader-cache="${KK_SHADER_CACHE:-disabled}" -Dxmlconfig=disabled \
        -Dzstd=disabled -Dlibunwind=disabled -Dvalgrind=disabled -Dlmsensors=disabled \
        -Dexpat=disabled -Dbuild-tests=false -Dvideo-codecs= \
        -Dvulkan-icd-dir=share/vulkan/icd.d
fi
ninja ${JOBS:+-j "$JOBS"} -C "$B" src/kosmickrisp/vulkan/libvulkan_kosmickrisp.dylib

mkdir -p "$OUT"
cp "$B/src/kosmickrisp/vulkan/libvulkan_kosmickrisp.dylib" "$OUT/libvulkan_kosmickrisp.dylib"
install_name_tool -id @rpath/libvulkan_kosmickrisp.dylib "$OUT/libvulkan_kosmickrisp.dylib"
xcrun -sdk iphoneos strip -x "$OUT/libvulkan_kosmickrisp.dylib"
ls -l "$OUT"
