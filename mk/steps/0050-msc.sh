#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Apple's Metal Shader Converter iOS library (app/Madeira/d3d12/libmetalirconverter.dylib), taken from the installer package
# MSC_PKG names, and checked against the hashes pinned in build/madeira-d3d12/deps.sh.
# inputs: build/madeira-d3d12/deps.sh
# outputs: app/Madeira/d3d12/libmetalirconverter.dylib
LIB=app/Madeira/d3d12/libmetalirconverter.dylib
if ! bash -c 'source build/madeira-d3d12/deps.sh' >/dev/null 2>&1; then
    [ -n "${MSC_PKG:-}" ] && [ -f "$MSC_PKG" ] \
        || { echo "::error::$LIB is missing or not the pinned one: set MSC_PKG to Apple's \"Metal Shader Converter 4.0 beta 4.pkg\""; exit 1; }
    rm -rf build/obj/msc
    pkgutil --expand-full "$MSC_PKG" build/obj/msc
    cp build/obj/msc/MetalShaderConverter.pkg/Payload/usr/local/lib_iOS/libmetalirconverter.dylib "$LIB"
    rm -rf build/obj/msc
fi
bash -c 'source build/madeira-d3d12/deps.sh'
