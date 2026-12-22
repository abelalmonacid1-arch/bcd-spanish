#!/bin/bash
# Copyright 2026 Connor Gow and 125hz. This file was taken from https://github.com/willfaust/Madeira (pull request #462)
# under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
# GPL-3.0-or-later WITH the Madeira Converter Exception, version 1.
# Build Mesa's OSMesa with the Zink driver for iOS (arm64) -> libOSMesa.dylib,
# staged at app/Madeira/gl/. Desktop OpenGL 3.3+ for the winios GL driver
# (build/win32u-unix/opengl_ios.c, "zink" backend): OSMesa renders into an
# IOSurface-backed buffer, Zink turns GL into Vulkan, MoltenVK
# (build/moltenvk-ios/build.sh) turns Vulkan into Metal.
#
# Mesa 25.0.x on purpose: OSMesa was removed in 25.1.
# OSMesa insists on a software gallium driver being built; softpipe is the one
# without LLVM. At runtime GALLIUM_DRIVER=zink selects Zink through the same
# software-winsys helper.
#
# Source: build/src/mesa-osmesa (build/pins.txt, tools/src.sh): Mesa 25.0.7 (the release tarball,
# sha256 592272df3cf01e85e7db300c449df5061092574d099da275d19e97ef0510f8a6) with Madeira's changes
# committed, from the bcd/osmesa-25.0.7 branch of ssig33/bcd-mesa. The changes modify Mesa and are
# offered under Mesa's licence (MIT). Python deps (meson, mako, pyyaml, ninja) come from
# toolchains/mesa-venv, created here when missing; bison and flex are the ones that ship with macOS.
# MoltenVK's headers come from build/src/moltenvk-stock (build/moltenvk-ios/build.sh).
#
# madeira-bcd: the same script as Madeira's apart from the places of the sources. Modified by BCD 2026-12-22.
set -eu
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HERE="$R/build/mesa-ios"
SRC="${MESA_SRC:-$("$R/tools/src.sh" mesa-osmesa)}"
MVK="${MOLTENVK_SRC:-$("$R/tools/src.sh" moltenvk-stock)}"
VENV="${MESA_VENV:-$R/toolchains/mesa-venv}"
B="${MESA_BUILD:-$R/build/obj/mesa-osmesa}"
OUT="$R/app/Madeira/gl"
SDK="$(xcrun --sdk iphoneos --show-sdk-path)"

if [ ! -x "$VENV/bin/meson" ] || [ ! -x "$VENV/bin/ninja" ]; then
    echo "Python build tools not found at $VENV; creating it"
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install -q meson==1.12.1 mako==1.4.3 pyyaml==6.0.4 packaging==26.4 ninja==1.13.2
fi
if [ ! -d "$MVK/Package" ]; then
    echo "MoltenVK is not built at $MVK; run build/moltenvk-ios/build.sh first" >&2
    exit 1
fi

export PATH="$VENV/bin:$PATH"

mkdir -p "$B"
sed "s|@SDK@|$SDK|g" "$HERE/ios-arm64.cross" > "$B/ios-arm64.cross"

# On-disk shader cache (ml1342): GLSL->NIR and Zink's SPIR-V/pipeline caches persist
# between runs, compressed with the SDK's zlib. The GL driver points
# MESA_SHADER_CACHE_DIR at Library/Caches (build/win32u-unix/opengl_ios.c).
CACHE_OPTS=(-Dshader-cache=enabled -Dshader-cache-default=true -Dshader-cache-max-size=256M -Dzlib=enabled)

if [ ! -f "$B/build.ninja" ]; then
    meson setup "$B" "$SRC" --cross-file "$B/ios-arm64.cross" \
        --buildtype=release -Db_ndebug=true --default-library=shared \
        -Dplatforms= \
        -Dgallium-drivers=softpipe,zink \
        -Dvulkan-drivers= \
        -Dosmesa=true \
        -Dopengl=true -Dgles1=disabled -Dgles2=disabled \
        -Dglx=disabled -Degl=disabled -Dgbm=disabled \
        -Dllvm=disabled "${CACHE_OPTS[@]}" -Dxmlconfig=disabled \
        -Dzstd=disabled -Dlibunwind=disabled -Dvalgrind=disabled -Dlmsensors=disabled \
        -Dexpat=disabled -Dbuild-tests=false \
        -Dvideo-codecs= \
        -Dmoltenvk-dir="$MVK"
else
    # an existing build dir from before ml1342 had the cache off
    meson configure "$B" "${CACHE_OPTS[@]}"
fi
ninja -C "$B" ${MESA_JOBS:+-j"$MESA_JOBS"}

mkdir -p "$OUT" "$R/app/Madeira/licenses"
cp "$B/src/gallium/targets/osmesa/libOSMesa.8.dylib" "$OUT/libOSMesa.dylib"
install_name_tool -id @rpath/libOSMesa.dylib "$OUT/libOSMesa.dylib"
xcrun -sdk iphoneos strip -x "$OUT/libOSMesa.dylib"
cp "$SRC/docs/license.rst" "$R/app/Madeira/licenses/Mesa-license.rst"
echo mesa-25.0.7 > "$OUT/libOSMesa.version"
ls -l "$OUT"
