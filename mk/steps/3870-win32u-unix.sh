#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Wine's win32u unix side for iOS (app/Madeira/libwin32u_unix.a).
# inputs: sub:wine build/win32u-unix build/freetype-ios/build.sh pin:freetype cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/libwin32u_unix.a
bash build/win32u-unix/build.sh
