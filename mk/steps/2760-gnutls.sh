#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# GnuTLS, nettle and GMP for iOS (toolchains/gnutls-ios).
# inputs: build/gnutls-ios cmd:xcodebuild%20-version cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
bash build/gnutls-ios/build.sh
[ -f toolchains/gnutls-ios/include/gnutls/gnutls.h ] || { echo "::error::gnutls headers missing"; exit 1; }
