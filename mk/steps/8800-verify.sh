#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The checks of what the build put in app/Madeira.
# runs: always
python3 tools/check-wine-fresh-shipped.py app/Madeira
python3 tools/check-wine-media-dlls.py app/Madeira/arm64ec-windows
python3 tools/check-optin-dlls-shipped.py app/Madeira/arm64ec-windows
python3 -B build/wine12/stage-single-engine-pe.py --audit-only
bash build/verify-pe.sh
for d in arm64ec aarch64 i386; do python3 tools/check-farm-imports.py --warn-only app/Madeira/$d-windows; done
python3 tools/check-opengl-shipped.py
python3 tools/check-vulkan-shipped.py
MISSING=""
for a in libgmp.a libgnutls.a libhogweed.a libnettle.a libntdll_unix.a libwin32u_unix.a libwineserver.a \
         libdxmt_combined.a libmadeira_rppairing.a; do
  [ -f "app/Madeira/$a" ] || MISSING="$MISSING app/Madeira/$a"
done
[ -z "$MISSING" ] || { echo "::error::archives missing ::$MISSING"; exit 1; }
