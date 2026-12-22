#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# KosmicKrisp (Vulkan on Metal 4) for iOS; a failure leaves vulkan = kosmickrisp out of the build.
# inputs: pin:mesa-kosmickrisp pin:spirv-tools pin:spirv-headers-tools pin:spirv-llvm-translator
# inputs: pin:spirv-headers-translator build/mesa-ios/build-kosmickrisp-bcd.sh build/mesa-ios/build-kosmickrisp.sh
# inputs: build/mesa-ios/kosmickrisp-ios-arm64.cross cmd:/opt/homebrew/opt/llvm@22/bin/llvm-config%20--version
# inputs: cmd:xcodebuild%20-version cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# failure: warn
export KK_LLVM_CONFIG=/opt/homebrew/opt/llvm@22/bin/llvm-config
if ! bash build/mesa-ios/build-kosmickrisp-bcd.sh; then
    rm -f app/Madeira/gl/libvulkan_kosmickrisp.dylib app/Madeira/gl/libvulkan_kosmickrisp.version \
        app/Madeira/licenses/KosmicKrisp-Mesa-license.rst app/Madeira/gl/libvulkan_kosmickrisp_real.dylib
    echo "::warning::KosmicKrisp was not built: vulkan = kosmickrisp stays off in this build"
    exit 1
fi
