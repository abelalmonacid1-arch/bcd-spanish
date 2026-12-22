#!/bin/bash
# Signed build of BCD for this team, then install on the iPhone.
# Run after run-workflow.py has finished (it stops before "Archive (unsigned)").
#
#   tools/local-build/sign-install.sh            # build + install
#   tools/local-build/sign-install.sh --no-install
#
# TEAM / BUNDLE_ID / DEVICE can be overridden from the environment.
set -euo pipefail
cd "$(dirname "$0")/../.."

TEAM=${TEAM:-QXF7ZWFA28}
BUNDLE_ID=${BUNDLE_ID:-com.thebcd69.bcd.QXF7ZWFA28}
DEVICE=${DEVICE:-00008160-0014719001980036}
DERIVED=build/xcode-derived
ARCHIVE=build/xcode-derived/Madeira-signed.xcarchive
PBX=app/Madeira.xcodeproj/project.pbxproj
LOG=tools/local-build/logs/sign-build.log
mkdir -p tools/local-build/logs

# The memory-host extension's bundle ID is written out in the project
# (com.thebcd69.bcd.MemoryHost); an embedded extension must carry the app's ID
# as its prefix, so derive it from MADEIRA_BUNDLE_IDENTIFIER for this build only.
cp "$PBX" "$PBX.local-bak"
trap 'mv "$PBX.local-bak" "$PBX"' EXIT
sed -i '' 's/PRODUCT_BUNDLE_IDENTIFIER = com\.thebcd69\.bcd\.MemoryHost;/PRODUCT_BUNDLE_IDENTIFIER = "$(MADEIRA_BUNDLE_IDENTIFIER).MemoryHost";/' "$PBX"

# archive, as the workflow's "Archive (unsigned)" does (Debug configuration). A plain
# "build" adds Madeira.debug.dylib (Xcode's debug dylib), and that app aborts at launch
# (abort_could_not_find_entry_point___debug_dylib).
echo "archiving (log: $LOG)"
rm -rf "$ARCHIVE"
if ! xcodebuild -project app/Madeira.xcodeproj -scheme Madeira -sdk iphoneos -configuration Debug \
    -destination 'generic/platform=iOS' -derivedDataPath "$DERIVED" -allowProvisioningUpdates \
    DEVELOPMENT_TEAM="$TEAM" MADEIRA_BUNDLE_IDENTIFIER="$BUNDLE_ID" CODE_SIGN_STYLE=Automatic \
    archive -archivePath "$ARCHIVE" > "$LOG" 2>&1; then
  grep -E "error:|Undefined symbol|^ld: " "$LOG" | head -40
  echo "build failed: $LOG"
  exit 1
fi

APP="$ARCHIVE/Products/Applications/Madeira.app"
echo "built: $APP"
codesign -dv "$APP" 2>&1 | grep -E "Identifier|TeamIdentifier"

[ "${1:-}" = "--no-install" ] && exit 0
xcrun devicectl device install app --device "$DEVICE" "$APP"
