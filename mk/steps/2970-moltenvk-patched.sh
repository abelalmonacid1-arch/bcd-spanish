#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The patched MoltenVK (app/Madeira/gl/libMoltenVK_patched.dylib, vulkan = moltenvk-patched).
# inputs: pin:moltenvk pin:spirv-cross build/moltenvk-ios/build-patched.sh cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/gl/libMoltenVK_patched.dylib
# failure: warn
if ! bash build/moltenvk-ios/build-patched.sh; then
    rm -f app/Madeira/gl/libMoltenVK_patched.dylib app/Madeira/gl/libMoltenVK_patched.dylib.tmp app/Madeira/gl/libMoltenVK_patched.version
    echo "::warning::The patched MoltenVK was not built: vulkan = moltenvk-patched stays off in this build"
    exit 1
fi
