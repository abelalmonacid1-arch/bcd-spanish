#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# d3d8to9.dll (Direct3D 8 on Direct3D 9, i386).
# inputs: third-party/d3d8to9 tools/build-d3d8to9-dll.sh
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
bash tools/build-d3d8to9-dll.sh || rc=$?
shipped > "$T/after"
if ! cmp -s "$T/before" "$T/after"; then
  echo "::error::a shipped DLL changed while d3d8to9.dll was built:"
  diff "$T/before" "$T/after" || true
  exit 1
fi
exit "$rc"
