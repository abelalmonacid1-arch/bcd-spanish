#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# MoltenVK v1.4.2 for iOS (app/Madeira/gl/libMoltenVK.dylib).
# inputs: pin:moltenvk-stock build/moltenvk-ios/build.sh cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/gl/libMoltenVK.dylib
bash build/moltenvk-ios/build.sh
