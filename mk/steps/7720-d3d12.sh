#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# madeira_d3d12.dll from source.
# inputs: madeira-d3d12 build/madeira-d3d12 tools/build-madeira-d3d12-dll.sh docs/local-build/BUILD-NUMBER
MAD_BUILD_ID="ipa $(grep -v '^#' docs/local-build/BUILD-NUMBER | tr -d '[:space:]')" bash tools/build-madeira-d3d12-dll.sh
