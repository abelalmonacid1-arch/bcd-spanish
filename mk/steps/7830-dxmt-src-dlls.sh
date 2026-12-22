#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# d3d10core-src.dll and winemetal-src.dll (the fresh 64-bit DXMT set).
# inputs: sub:dxmt tools/build-dxmt-src-dlls.sh cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# failure: warn
shipped() {
  for f in app/Madeira/arm64ec-windows/{d3d9,d3d11,dxgi,d3d10core,winemetal}.dll; do
    [ -f "$f" ] && shasum -a 256 "$f"
  done
  return 0
}
T="$(mktemp -d)"
shipped > "$T/before"
rc=0
bash tools/build-dxmt-src-dlls.sh || rc=$?
shipped > "$T/after"
if ! cmp -s "$T/before" "$T/after"; then
  echo "::error::a shipped DLL changed while d3d10core-src.dll and winemetal-src.dll was built:"
  diff "$T/before" "$T/after" || true
  exit 1
fi
exit "$rc"
