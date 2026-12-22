#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# dxgi-src.dll (DXMT dxgi from source, IDXGIFactory7).
# inputs: pin:dxmt-dxgi-src pin:dxmt-base tools/build-dxgi-dll.sh tests/host/check-x64-graphics-entry.py
# outputs: app/Madeira/arm64ec-windows/dxgi-src.dll
bash tools/build-dxgi-dll.sh
