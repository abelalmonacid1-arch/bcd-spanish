#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# FreeType for iOS (build/freetype-ios), linked into libwin32u_unix.a.
# inputs: pin:freetype build/freetype-ios/build.sh cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
bash build/freetype-ios/build.sh
