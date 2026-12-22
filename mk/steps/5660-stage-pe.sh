#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Stage the Wine 12 PE farms, profiles, Vulkan, Gecko, spatial audio and NLS.
# inputs: build/wine12
python3 -B build/wine12/stage-single-engine-pe.py --skip-audit
