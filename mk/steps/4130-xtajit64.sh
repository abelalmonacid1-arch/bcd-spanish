#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# xtajit64.dll and xtajit64-avx.dll (FEX for ARM64EC).
# inputs: pin:fex-xtajit64 tools/build-xtajit64.sh
# outputs: app/Madeira/arm64ec-windows/xtajit64.dll app/Madeira/arm64ec-windows/xtajit64-avx.dll
export BCD_FEX_READFILE_RWX=1 BCD_FEX_AVXHIGH=wine12 BCD_RTCS_TRACE=0
path_without_homebrew_prefix
bash tools/build-xtajit64.sh
