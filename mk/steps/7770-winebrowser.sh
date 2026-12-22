#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# BCD's winebrowser.exe (three farms).
# inputs: tools/build-bcd-openurl.sh bcd-openurl
# failure: warn
bash tools/build-bcd-openurl.sh
for f in app/Madeira/arm64ec-windows/winebrowser.exe app/Madeira/aarch64-windows/winebrowser.exe app/Madeira/i386-windows/winebrowser.exe; do
  LC_ALL=C grep -aq "\[open-url\] madeira-bcd" "$f" || { echo "::warning::$f is not BCD's winebrowser.exe"; exit 1; }
done
