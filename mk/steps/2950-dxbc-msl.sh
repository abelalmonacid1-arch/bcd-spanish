#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The shader translator for iOS (app/Madeira/gl/libbcd-dxbc-msl.dylib): vkd3d-shader's DXBC to MSL.
# inputs: pin:wine-vkd3d-msl build/vkd3d-msl cmd:xcodebuild%20-version cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/gl/libbcd-dxbc-msl.dylib
# failure: warn
bash build/vkd3d-msl/build.sh "$(tools/src.sh wine-vkd3d-msl)" app/Madeira/gl ios
mv -f app/Madeira/gl/libbcd-dxbc-msl.LICENSE.txt app/Madeira/licenses/libbcd-dxbc-msl.LICENSE.txt
mv -f app/Madeira/gl/libbcd-dxbc-msl.SOURCE.txt app/Madeira/licenses/libbcd-dxbc-msl.SOURCE.txt
