#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The kk-retry shim in front of KosmicKrisp.
# inputs: build/mesa-ios/kk-retry cmd:xcodebuild%20-version cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# inputs: pin:mesa-kosmickrisp build/mesa-ios/build-kosmickrisp-bcd.sh build/mesa-ios/build-kosmickrisp.sh
# outputs: app/Madeira/gl/libvulkan_kosmickrisp.dylib app/Madeira/gl/libvulkan_kosmickrisp_real.dylib
# failure: warn
[ -f app/Madeira/gl/libvulkan_kosmickrisp.dylib ] || { echo 'no KosmicKrisp: nothing to wrap'; exit 0; }
bash build/mesa-ios/kk-retry/build.sh
