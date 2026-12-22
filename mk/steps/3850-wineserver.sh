#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# wineserver for iOS (app/Madeira/libwineserver.a).
# inputs: sub:wine build/wineserver build/hidpad cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/libwineserver.a
bash build/wineserver/build.sh
