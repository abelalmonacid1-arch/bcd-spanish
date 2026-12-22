#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# d3d11-src.dll (DXMT d3d11 from source, SwapDeviceContextState).
# inputs: pin:dxmt-d3d11-src pin:dxmt-base tools/build-d3d11-dll.sh cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/arm64ec-windows/d3d11-src.dll
bash tools/build-d3d11-dll.sh
