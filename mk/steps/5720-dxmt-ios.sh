#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# DXMT's iOS side, combined with LLVM into app/Madeira/libdxmt_combined.a.
# inputs: sub:dxmt pin:llvm-15 build/dxmt-ios/build.sh cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/libdxmt_combined.a
bash build/dxmt-ios/build.sh
cd build/dxmt-ios
rm -f libdxmt_combined.a
xcrun -sdk iphoneos libtool -static -o libdxmt_combined.a obj/*.o "$R"/build/obj/llvm-15/ios/lib/*.a
cp libdxmt_combined.a "$R/app/Madeira/"
