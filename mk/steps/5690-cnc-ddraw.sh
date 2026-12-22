#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# cnc-ddraw.dll (DirectDraw replacement, i386).
# inputs: third-party/cnc-ddraw tools/build-cnc-ddraw-dll.sh
# failure: warn
shipped() {
  for f in app/Madeira/i386-windows/{d3d8,d3d9,d3d9shim,d3d9-emulated,d3d11,dxgi,d3d10core,winemetal,ddraw,wined3d,d3dx9_43}.dll; do
    [ -f "$f" ] && shasum -a 256 "$f"
  done
  return 0
}
T="$(mktemp -d)"
shipped > "$T/before"
rc=0
bash tools/build-cnc-ddraw-dll.sh || rc=$?
shipped > "$T/after"
if ! cmp -s "$T/before" "$T/after"; then
  echo "::error::a shipped DLL changed while cnc-ddraw.dll was built:"
  diff "$T/before" "$T/after" || true
  exit 1
fi
exit "$rc"
