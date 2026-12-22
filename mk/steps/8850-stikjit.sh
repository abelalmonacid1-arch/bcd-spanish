#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# StikJIT's interface for this Swift.
# inputs: app/Frameworks/StikJIT.xcframework cmd:xcrun%20swift%20--version
python3 tools/stikjit-interface-compat.py app/Frameworks/StikJIT.xcframework
