#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# DXMT's AIR shader headers, and the pinned Metal Shader Converter.
# inputs: sub:dxmt build/madeira-d3d12/deps.sh cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
OUT="$R/build/dxmt-ios/shader-headers"
mkdir -p "$OUT"
cd "$OUT"
for s in air_msad air_samplepos air_tessellation; do
  xcrun -sdk macosx metal -o "$s.air" -c "$R/dxmt/src/airconv/shaders/$s.metal" -std=metal3.1 --target=air64-apple-macos14.0
  xxd -i "$s.air" | sed "s/${s}_air/${s}/g" > "$s.h"
done
cd "$R"
bash -c 'source build/madeira-d3d12/deps.sh'
