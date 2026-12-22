#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Mesa's OSMesa with Zink for iOS (app/Madeira/gl/libOSMesa.dylib).
# inputs: pin:mesa-osmesa pin:moltenvk-stock build/mesa-ios/build.sh build/mesa-ios/ios-arm64.cross
# inputs: cmd:xcodebuild%20-version cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/gl/libOSMesa.dylib
bash build/mesa-ios/build.sh
