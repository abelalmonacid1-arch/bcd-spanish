#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The version in Info.plist.
# inputs: docs/local-build/BUILD-NUMBER cmd:git%20rev-parse%20HEAD
n=$(grep -v '^#' docs/local-build/BUILD-NUMBER | tr -d '[:space:]')
P=app/Madeira/Info.plist
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString 0.1.$n" -c "Set :CFBundleVersion $n" "$P"
for kv in "MadeiraCommit:$(git rev-parse HEAD)" "MadeiraRepo:ssig33/bcd-games" "MadeiraBuilt:$(date -u +%Y-%m-%dT%H:%M:%SZ)"; do
  k=${kv%%:*}; v=${kv#*:}
  /usr/libexec/PlistBuddy -c "Delete :$k" "$P" > /dev/null 2>&1 || true
  /usr/libexec/PlistBuddy -c "Add :$k string $v" "$P"
done
