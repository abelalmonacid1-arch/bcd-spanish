#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build machine tools: Homebrew formulae, llvm-mingw, the Metal toolchain, Rust's iOS target.
# outputs: toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin/arm64ec-w64-mingw32-clang++
set -eo pipefail
xcodebuild -version
xcrun --sdk iphoneos --show-sdk-path
for f in bison llvm lld llvm@22 ninja meson cabextract msitools; do
    brew list --versions "$f" >/dev/null || brew install "$f"
done
if [ ! -x "$MINGW_DIR/bin/arm64ec-w64-mingw32-clang++" ]; then
    mkdir -p toolchains
    curl -fL --retry 3 --retry-delay 5 -o build/obj/llvm-mingw.tar.xz \
        https://github.com/mstorsjo/llvm-mingw/releases/download/20260421/llvm-mingw-20260421-ucrt-macos-universal.tar.xz
    tar -xJf build/obj/llvm-mingw.tar.xz -C toolchains/
    rm -f build/obj/llvm-mingw.tar.xz
fi
"$MINGW_DIR/bin/arm64ec-w64-mingw32-clang++" --version | head -1
xcrun -sdk macosx metal --version 2>&1 | head -1 || xcodebuild -downloadComponent MetalToolchain
xcrun -sdk macosx metal --version >/dev/null
rustup target add aarch64-apple-ios
