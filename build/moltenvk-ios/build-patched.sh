#!/bin/bash
# Portions copyright 2026 Connor Gow: code taken from https://github.com/willfaust/Madeira (pull request #462)
# under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
# Portions copyright 2026 RageMC: code taken from https://github.com/thebcd69/bcd-games (pull request #57 by RageMC)
# under GPL-3.0-or-later with the Madeira Converter Exception and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
# GPL-3.0-or-later WITH the Madeira Converter Exception, version 1.
#
# Build the PATCHED MoltenVK (Vulkan on Metal) for iOS and stage it at app/Madeira/gl/libMoltenVK_patched.dylib, the second,
# opt-in Vulkan library: only a game whose own file says `vulkan = moltenvk-patched` loads it (WineProcessBridge.m), and then Zink
# loads it too (build/win32u-unix/opengl_ios.c), so one MoltenVK runs in the process. libMoltenVK.dylib (build.sh: plain v1.4.2, unmodified)
# is not touched and stays the library of `vulkan = moltenvk` and of Zink. A failure of this script only leaves the second library out
# of the build (the workflow step continues on error), and a game that asks for it then keeps Vulkan off and the log says so.
#
# Source (build/pins.txt, tools/src.sh; Modified by BCD 2026-12-22):
#   build/src/moltenvk     MoltenVK v1.4.2 (db66022459ffb663aa2b50f6b018bc2e124f5edf) with one commit on top: MoltenVK commits made after
#                          it, open MoltenVK pull requests and the fixes of github.com/nivogli/MoltenVK, and a few local fixes (the set that
#                          gets Enshrouded, Steam 1203620, compiling its shaders on an iPad, bcd-games pull request #57). It moves
#                          ExternalRevisions/SPIRV-Cross_repo_revision to aa217aeb.
#   build/src/spirv-cross  SPIRV-Cross at that commit with one commit on top (instance_relative_patch_id for tessellation's
#                          gl_PrimitiveID); fetchDependencies is given it with --spirv-cross-root.
# Everything else fetchDependencies downloads is what v1.4.2 pins (ExternalRevisions): cereal, Vulkan-Headers, SPIRV-Tools with
# SPIRV-Headers, Vulkan-Tools and volk. External/build is made again only when one of those pins or the SPIRV-Cross commit changes
# (the stamp External/.bcd-patched-deps); the first run takes a while, later ones only rebuild MoltenVK.
#
# Environment: MOLTENVK_PATCHED_SRC, MOLTENVK_PATCHED_SPIRV_CROSS_SRC (the two folders), MOLTENVK_PATCHED_OUT (the output folder, default
# app/Madeira/gl), MOLTENVK_JOBS (xcodebuild's -jobs).
set -eu
R="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SRC="${MOLTENVK_PATCHED_SRC:-$("$R/tools/src.sh" moltenvk)}"
SPC="${MOLTENVK_PATCHED_SPIRV_CROSS_SRC:-$("$R/tools/src.sh" spirv-cross)}"
OUT="${MOLTENVK_PATCHED_OUT:-$R/app/Madeira/gl}"
LIB=libMoltenVK_patched.dylib
trap 'rm -f "$OUT/$LIB.tmp"' EXIT

# 1-3. MoltenVK v1.4.2 with BCD's change (build/src/moltenvk) and SPIRV-Cross with BCD's change on the commit that MoltenVK's
# ExternalRevisions names (build/src/spirv-cross); both from build/pins.txt (tools/src.sh).
cd "$SRC"
if [ "$(cat ExternalRevisions/SPIRV-Cross_repo_revision)" != "$(git -C "$SPC" rev-parse HEAD~1)" ]; then
    echo "the patched MoltenVK wants SPIRV-Cross $(cat ExternalRevisions/SPIRV-Cross_repo_revision), build/src/spirv-cross is on $(git -C "$SPC" rev-parse HEAD~1)" >&2
    exit 1
fi

# 4. The dependencies (External/): once per set of pins and patch.
DEPS_ID="$({ find ExternalRevisions -name '*_repo_revision' | LC_ALL=C sort | xargs cat; git -C "$SPC" rev-parse HEAD; } | shasum -a 256 | cut -c1-16)"
if [ ! -d External/build ] || [ "$(cat External/.bcd-patched-deps 2>/dev/null)" != "$DEPS_ID" ]; then
    rm -rf External/build External/.bcd-patched-deps
    ./fetchDependencies --ios --spirv-cross-root "$SPC"
    printf '%s\n' "$DEPS_ID" > External/.bcd-patched-deps
fi

# 5. MoltenVK. MOLTENVK_JOBS: xcodebuild's -jobs (default: Xcode's own choice). The Makefile finds xcodebuild on the PATH and turns every
# variable given on its command line into a preprocessor definition, so a shim in front of it is the way to add the flag.
if [ -n "${MOLTENVK_JOBS:-}" ]; then
    shim="$(mktemp -d)"
    printf '#!/bin/sh\nexec "%s" -jobs %s "$@"\n' "$(command -v xcodebuild)" "$MOLTENVK_JOBS" > "$shim/xcodebuild"
    chmod +x "$shim/xcodebuild"
    export PATH="$shim:$PATH"
fi
make ios

# 6. Stage it: under its own name and install name, written to a temporary file first so that a failure leaves no half-made library.
BIN="$SRC/Package/Release/MoltenVK/dynamic/MoltenVK.xcframework/ios-arm64/MoltenVK.framework/MoltenVK"
[ -f "$BIN" ] || { echo "the MoltenVK build left no $BIN" >&2; exit 1; }
mkdir -p "$OUT"
cp "$BIN" "$OUT/$LIB.tmp"
install_name_tool -id "@rpath/$LIB" "$OUT/$LIB.tmp"
mv "$OUT/$LIB.tmp" "$OUT/$LIB"
printf 'v1.4.2+bcd-patched.%s spirv-cross=%s\n' "$(git -C "$SRC" rev-parse --short=12 HEAD)" \
    "$(git -C "$SPC" rev-parse --short=8 HEAD)" > "$OUT/libMoltenVK_patched.version"
ls -l "$OUT/$LIB" "$OUT/libMoltenVK_patched.version"
