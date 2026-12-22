#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# LLVM 15.0.7 for iOS (static libraries for DXMT's airconv), with a host llvm-tblgen.
# inputs: pin:llvm-15 cmd:xcodebuild%20-version cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
SRC="$(tools/src.sh llvm-15)/llvm"
B="$R/build/obj/llvm-15"
cmake -S "$SRC" -B "$B/host" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=/usr/bin/clang -DCMAKE_CXX_COMPILER=/usr/bin/clang++ \
  -DLLVM_TARGETS_TO_BUILD="" -DLLVM_INCLUDE_TESTS=Off \
  -DLLVM_INCLUDE_EXAMPLES=Off -DLLVM_INCLUDE_BENCHMARKS=Off
cmake --build "$B/host" --target llvm-tblgen -j"$NCPU"
cmake -S "$SRC" -B "$B/ios" -G Ninja \
  -DCMAKE_SYSTEM_NAME=iOS \
  -DCMAKE_OSX_SYSROOT="$(xcrun --sdk iphoneos --show-sdk-path)" \
  -DCMAKE_OSX_ARCHITECTURES=arm64 \
  -DCMAKE_OSX_DEPLOYMENT_TARGET=17.0 \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=/usr/bin/clang -DCMAKE_CXX_COMPILER=/usr/bin/clang++ \
  -DLLVM_TABLEGEN="$B/host/bin/llvm-tblgen" \
  -DCMAKE_MACOSX_BUNDLE=OFF \
  -DLLVM_BUILD_UTILS=Off -DLLVM_BUILD_TOOLS=Off \
  -DLLVM_TARGETS_TO_BUILD="" \
  -DLLVM_INCLUDE_TESTS=Off -DLLVM_INCLUDE_EXAMPLES=Off \
  -DLLVM_INCLUDE_BENCHMARKS=Off -DLLVM_INCLUDE_UTILS=Off \
  -DLLVM_ENABLE_TERMINFO=Off -DLLVM_ENABLE_LIBXML2=Off \
  -DLLVM_ENABLE_ZSTD=Off -DLLVM_ENABLE_ZLIB=Off
# The static libraries only (lib/*.a): the rest (tools, the Hello plugin) are links iOS's ld refuses, and DXMT takes none of it.
LIBS=$(ninja -C "$B/ios" -t targets all | sed -n 's#^\(lib/lib[^:]*\.a\):.*#\1#p')
ninja -C "$B/ios" -j"$NCPU" $LIBS
n=$(ls "$B"/ios/lib/*.a | wc -l | tr -d ' ')
[ "$n" -ge 5 ] || { echo "::error::LLVM for iOS has $n static libraries"; exit 1; }
