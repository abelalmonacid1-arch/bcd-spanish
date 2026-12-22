#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The WOW64 xtajit.dll (FEX for 32-bit programs).
# inputs: pin:fex-xtajit-wow64 tools/build-xtajit-wow64.sh tools/xtajit-wow64.exports
# outputs: app/Madeira/aarch64-windows/xtajit.dll
path_without_homebrew_prefix
bash tools/build-xtajit-wow64.sh
