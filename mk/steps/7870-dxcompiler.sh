#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# DXC for ARM64EC (dxcompiler-optin.dll).
# inputs: pin:dxc-arm64ec tools/build-dxcompiler.sh build/dxc-win/mingw-arm64ec.cmake tools/check-dxcompiler-shipped.py
# outputs: app/Madeira/arm64ec-windows/dxcompiler-optin.dll
# failure: warn
export PATH="/opt/homebrew/opt/llvm@22/bin:$PATH"
bash tools/build-dxcompiler.sh
