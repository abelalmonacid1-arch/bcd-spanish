#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Stage the Wine 12 PE farms, profiles, Vulkan, Gecko, spatial audio and NLS.
# inputs: build/wine12 build/wine-i386 sub:wine sub:dxmt tools/build-spatial-audio.py
# inputs: pin:wine-pe-mfasfsrcsnk-winedmo pin:wine-pe-win64-crt pin:wine-pe-kernel32-usd-direct pin:wine-pe-combase-implicit-mta pin:wine-pe-dcomp-null pin:wine-pe-kernelbase-fibertrace pin:wine-pe-zero-mitigation-diag pin:wine-pe-ntdll-sync pin:wine-pe-ntdll-xsec pin:wine-pe-ucrtbase-x64-math pin:wine-pe-explorer-desktop-drag pin:wine-pe-shell32-navpane-null
python3 -B build/wine12/stage-single-engine-pe.py --skip-audit
