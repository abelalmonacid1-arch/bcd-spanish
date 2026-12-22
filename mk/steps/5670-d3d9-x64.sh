#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# d3d9-dxmt.dll (DXMT Direct3D 9 for 64-bit games, arm64ec).
# inputs: pin:dxmt-d3d9-x64 tools/build-d3d9-x64-dll.sh cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/arm64ec-windows/d3d9-dxmt.dll
# failure: warn
shipped() {
  for f in app/Madeira/arm64ec-windows/{d3d9,d3d11,dxgi,d3d10core,winemetal}.dll app/Madeira/i386-windows/{d3d9,d3d9shim,d3d9-emulated,d3d11,dxgi,d3d10core,winemetal}.dll; do
    [ -f "$f" ] && shasum -a 256 "$f"
  done
  return 0
}
T="$(mktemp -d)"
shipped > "$T/before"
rc=0
bash tools/build-d3d9-x64-dll.sh || rc=$?
shipped > "$T/after"
if ! cmp -s "$T/before" "$T/after"; then
  echo "::error::a shipped DLL changed while d3d9-dxmt.dll was built:"
  diff "$T/before" "$T/after" || true
  exit 1
fi
exit "$rc"
