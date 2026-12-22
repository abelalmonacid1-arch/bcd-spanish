#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# FEX for iOS: the static libraries Xcode links (FEX/build-ios).
# inputs: sub:FEX cmd:xcodebuild%20-version cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: FEX/build-ios/FEXCore/Source/libFEXCore.a FEX/build-ios/FEXCore/Source/libFEXCore_Base.a
cmake -S FEX -B FEX/build-ios -G Ninja \
  -DCMAKE_SYSTEM_NAME=iOS \
  -DCMAKE_SYSTEM_PROCESSOR=aarch64 \
  -DCMAKE_OSX_SYSROOT="$(xcrun --sdk iphoneos --show-sdk-path)" \
  -DCMAKE_OSX_ARCHITECTURES=arm64 \
  -DCMAKE_OSX_DEPLOYMENT_TARGET=17.0 \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_MACOSX_BUNDLE=OFF \
  -DBUILD_TESTING=OFF -DBUILD_FEXCONFIG=OFF -DBUILD_THUNKS=OFF \
  -DENABLE_LTO=OFF -DENABLE_CCACHE=OFF \
  -DTUNE_CPU=generic -DTUNE_ARCH=generic \
  -DCMAKE_DISABLE_FIND_PACKAGE_fmt=ON
cmake --build FEX/build-ios -j"$NCPU" \
  --target FEXCore FEXCore_Base JemallocLibs cephes_128bit softfloat_3e fmt xxhash
for a in FEXCore/Source/libFEXCore.a FEXCore/Source/libFEXCore_Base.a \
         FEXCore/Source/libJemallocLibs.a External/cephes/libcephes_128bit.a \
         External/fmt/libfmt.a External/SoftFloat-3e/libsoftfloat_3e.a \
         External/xxhash/cmake_unofficial/libxxhash.a; do
  [ -f "FEX/build-ios/$a" ] || { echo "::error::FEX/build-ios/$a missing"; exit 1; }
done
