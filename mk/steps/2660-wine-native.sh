#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Native Wine for the host-side tools (widl, wrc, wmc, winebuild, winegcc) and nls.
# inputs: sub:wine
cd wine
mkdir -p build-native
cd build-native
../configure > "$R/build/logs/wine-native-configure.log" 2>&1 || true
make -j"$NCPU" tools/all tools/widl/all tools/winebuild/all tools/winegcc/all \
  tools/wrc/all tools/wmc/all include/all nls/all
[ -x tools/widl/widl ] || { echo "::error::native widl not built (build/logs/wine-native-configure.log)"; exit 1; }
