#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Install the signed app of build/out/Madeira.xcarchive on a device.
#   DEVICE  the device's UDID or name (xcrun devicectl list devices)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
: "${DEVICE:?set DEVICE}"
xcrun devicectl device install app --device "$DEVICE" build/out/Madeira.xcarchive/Products/Applications/Madeira.app
