#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# libmadeira_rppairing.a (Built-in StikJIT pairing).
# inputs: build/rppairing-ios cmd:xcodebuild%20-version cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/libmadeira_rppairing.a
bash build/rppairing-ios/build.sh
