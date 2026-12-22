#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Wine configured for iOS (build-macos): the cross tree's headers and config.h with the iOS SDK fix-ups.
# inputs: sub:wine build/wine-macos cmd:xcodebuild%20-version cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
cd wine
mkdir -p build-macos
cd build-macos
../configure --enable-win64 --disable-tests \
  CC="xcrun -sdk iphoneos clang -arch arm64 -miphoneos-version-min=17.0" \
  CROSSCC="xcrun -sdk iphoneos clang -arch arm64 -miphoneos-version-min=17.0" \
  --host=aarch64-apple-darwin --build=x86_64-apple-darwin \
  --with-wine-tools="$R/wine/build-native" \
  --without-freetype --without-fontconfig \
  --without-x --without-opengl --without-vulkan \
  --without-gnutls --without-pcsclite --without-usb \
  --without-v4l2 --without-gphoto --without-inotify \
  --without-sane --without-pulse --without-alsa --without-oss \
  --without-capi --without-cups --without-krb5 --without-ldap \
  --without-netapi --without-sdl --without-udev --without-unwind \
  > "$R/build/logs/wine-macos-configure.log" 2>&1 || true
cd "$R"
make -C wine/build-macos include/all -j"$NCPU" > "$R/build/logs/wine-macos-include.log" 2>&1 || true
cp -n wine/build-native/include/*.h wine/build-macos/include/ 2>/dev/null || true
CFG=wine/build-macos/include/config.h
[ -f "$CFG" ] || { echo "::error::$CFG missing (build/logs/wine-macos-configure.log)"; exit 1; }
cat build/wine-macos/config-ios.h >> "$CFG"
[ -f wine/build-macos/include/dwrite.h ] || { echo "::error::dwrite.h missing in the cross tree"; exit 1; }
