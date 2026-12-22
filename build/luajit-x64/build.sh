#!/bin/bash
# Copyright 2026 Connor Gow. This file was taken from https://github.com/willfaust/Madeira (pull request #462)
# under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
# GPL-3.0-or-later WITH the Madeira Converter Exception, version 1.
# Portions copyright 2026 Paulo Eduardo Correa: code taken from https://github.com/thebcd69/bcd-games (pull request #51 by pauloec)
# under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
# Build an x86-64 Windows lua51.dll (LuaJIT 2.1) that Madeira can run, and
# stage the standard and C-style comment variants under app/Madeira/compat.
#
# Why this exists: LOVE games (Balatro, ...) ship LuaJIT built in the old
# 32-bit-GC-pointer mode, which requires every GC object to live below 2 GB.
# iOS cannot map anything down there, so luaL_newstate() returns NULL and
# love.exe crashes on its first Lua call. The wineserver maps this build in
# place of such a lua51.dll when it is loaded, leaving the game's file alone
# (build/wineserver/luajit_compat.c).
#
# Build options, all deliberate:
#   GC64 (the v2.1 default on x64)  64-bit GC references: no low-2GB heap.
#   LUAJIT_DISABLE_JIT              interpreter only. The trace compiler wants
#                                   its machine code within +-2 GB of the VM
#                                   and rewrites it in place; under FEX that is
#                                   self-modifying x86 code on every trace. The
#                                   interpreter is static code FEX translates once.
#   LUAJIT_NO_UNWIND                internal error unwinding. The Windows default
#                                   raises an SEH exception for EVERY lua_error
#                                   (pcall/error are routine in LOVE); internal
#                                   unwinding never leaves the VM.
#
# Source: LuaJIT v2.1 at ea9eb7edb5eac4a9d175d74523db34fac0fa5180 with one commit on top per variant
# (build/pins.txt: luajit-stock, the diagnostic for C-style comments; luajit-comments, C-style comments
# accepted), from ssig33/bcd-luajit (tools/src.sh). The version LuaJIT puts in the DLL is the committer
# time of ea9eb7e, as a build from that commit gets it.
#
# madeira-bcd: the same script as Madeira's apart from the place and the pin of the source, and the
# check at the end that the DLL it built really is the GC64 build. Modified by BCD 2026-12-22.
set -eu
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT="$R/app/Madeira/compat/love"
LUAJIT_RELVER=1793383622   # git show -s --format=%ct ea9eb7edb5eac4a9d175d74523db34fac0fa5180
export PATH="${LLVM_MINGW_BIN:-$R/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin}:$PATH"
export MACOSX_DEPLOYMENT_TARGET=14.0   # LuaJIT's Makefile demands it for the macOS-hosted build tools

build_dll() {
    local source="$1" destination="$2"
    make -C "$source/src" clean >/dev/null
    make -C "$source/src" -j"${LUAJIT_JOBS:-$(sysctl -n hw.ncpu)}" \
        HOST_CC="xcrun clang" \
        CROSS=x86_64-w64-mingw32- \
        TARGET_SYS=Windows \
        BUILDMODE=dynamic \
        XCFLAGS="-DLUAJIT_DISABLE_JIT -DLUAJIT_NO_UNWIND" \
        GIT_RELVER="echo $LUAJIT_RELVER > luajit_relver.txt" \
        lua51.dll

    mkdir -p "$destination"
    x86_64-w64-mingw32-strip -o "$destination/lua51.dll" "$source/src/lua51.dll"
    if LC_ALL=C grep -aq NtAllocateVirtualMemory "$destination/lua51.dll"; then
        echo "$destination/lua51.dll still holds the low-memory allocator: it is not a GC64 build" >&2
        rm -f "$destination/lua51.dll"
        return 1
    fi
}

set -o pipefail
STOCK="$("$R/tools/src.sh" luajit-stock)"
build_dll "$STOCK" "$OUT"
echo ea9eb7ed > "$OUT/lua51.dll.version"
cp "$STOCK/COPYRIGHT" "$R/app/Madeira/licenses/LuaJIT-MIT.txt"
build_dll "$("$R/tools/src.sh" luajit-comments)" "$R/app/Madeira/compat/lua-c-comments"
