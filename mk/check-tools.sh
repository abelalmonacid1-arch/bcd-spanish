# SPDX-License-Identifier: GPL-3.0-or-later
# What the checks need besides the build (mk/check.py runs it first, after mk/env.sh; what is there already is kept).
set -euo pipefail
command -v ffmpeg >/dev/null || brew install ffmpeg
docker info >/dev/null 2>&1 || { echo "the checks need a running Docker (for example: brew install docker colima; colima start)"; exit 1; }

# LLVM 15 for this Mac with its bitcode reader and writer, in the host tree of mk/steps/4190-llvm-ios.sh
ninja -C build/obj/llvm-15/host $(printf 'LLVM%s ' BitWriter Analysis ProfileData DebugInfoDWARF Object MCParser MC TextAPI \
    DebugInfoCodeView BitReader Core Remarks BitstreamReader BinaryFormat Support Demangle)
# dxc for this Mac, in the host tree of tools/build-dxcompiler.sh
ninja -C build/obj/dxc/host dxc
# Wine's dumper and vkd3d-shader's generated parsers, in the native tree of mk/steps/2660-wine-native.sh
make -C wine/build-native -j"$NCPU" tools/winedump/winedump \
    $(printf 'libs/vkd3d/libs/vkd3d-shader/%s ' hlsl.tab.c hlsl.tab.h hlsl.yy.c preproc.tab.c preproc.tab.h preproc.yy.c)
. build/wine-mono/pin.sh
[ -f "build/wine-mono/wine-mono-$WINE_MONO_VER-x86.tar.xz" ] || bash build/wine-mono/fetch.sh
docker build -q -t bcd-host-wine tests/host/wine
docker build -q --platform linux/amd64 -t bcd-host-amd64 tests/host/amd64
