#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The signed archive and the IPA: build/out/Madeira.xcarchive, build/out/BCD.ipa.
#   TEAM_ID    the Apple Developer team that signs
#   BUNDLE_ID  the app's bundle identifier (its extensions get <BUNDLE_ID>.JITHelper and <BUNDLE_ID>.MemoryHost)
# archive, not build: a Debug "build" adds Madeira.debug.dylib, and that app aborts at launch
# (abort_could_not_find_entry_point___debug_dylib).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
: "${TEAM_ID:?set TEAM_ID}" "${BUNDLE_ID:?set BUNDLE_ID}"
OUT=build/out
ARCHIVE="$OUT/Madeira.xcarchive"
LOG=build/logs/archive.log
mkdir -p "$OUT" build/logs
rm -rf "$ARCHIVE"
# The version (docs/local-build/BUILD-NUMBER) and the commit go into the Info.plists as build settings.
N=$(grep -v '^#' docs/local-build/BUILD-NUMBER | tr -d '[:space:]')
echo "== archive (log: $LOG)"
if ! xcodebuild -project app/Madeira.xcodeproj -scheme Madeira -sdk iphoneos -configuration Debug \
    -destination 'generic/platform=iOS' -derivedDataPath build/xcode-derived -allowProvisioningUpdates \
    DEVELOPMENT_TEAM="$TEAM_ID" MADEIRA_BUNDLE_IDENTIFIER="$BUNDLE_ID" CODE_SIGN_STYLE=Automatic \
    MARKETING_VERSION="0.1.$N" CURRENT_PROJECT_VERSION="$N" MADEIRA_COMMIT="$(git rev-parse HEAD)" \
    MADEIRA_BUILT="$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    archive -archivePath "$ARCHIVE" > "$LOG" 2>&1; then
    grep -E "error:|Undefined symbol|^ld: " "$LOG" | head -40
    echo "archive failed: $LOG"
    exit 1
fi
APP="$ARCHIVE/Products/Applications/Madeira.app"
codesign -dv "$APP" 2>&1 | grep -E "^Identifier|^TeamIdentifier"
rm -rf "$OUT/ipa" "$OUT/BCD.ipa"
mkdir -p "$OUT/ipa/Payload"
ditto "$APP" "$OUT/ipa/Payload/Madeira.app"
(cd "$OUT/ipa" && zip -qry ../BCD.ipa Payload)
rm -rf "$OUT/ipa"
python3 tools/build-spatial-audio.py --ipa "$OUT/BCD.ipa"
echo "built $OUT/BCD.ipa"
