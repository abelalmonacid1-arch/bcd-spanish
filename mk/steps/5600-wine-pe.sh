#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Wine 12 PE modules and profiles (arm64ec, aarch64, i386).
# inputs: sub:wine build/wine12 tools/verify-wine-mfasfsrcsnk-winedmo.py pin:wine-pe-mfasfsrcsnk-winedmo
# inputs: pin:wine-pe-win64-crt pin:wine-pe-kernel32-usd-direct pin:wine-pe-combase-implicit-mta pin:wine-pe-dcomp-null
# inputs: pin:wine-pe-kernelbase-fibertrace pin:wine-pe-zero-mitigation-diag pin:wine-pe-ntdll-sync
# inputs: pin:wine-pe-ntdll-xsec pin:wine-pe-ucrtbase-x64-math pin:wine-pe-explorer-desktop-drag
# inputs: pin:wine-pe-shell32-navpane-null
bash build/wine12/build-single-engine-pe.sh all
