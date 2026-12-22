#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Verify the three PR #95 FEX changes in the ARM64EC FEX variant (build/src/fex-xtajit64): SMC host granule, opt-in Apple
features, spin-park."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FEX_SRC = ROOT / "build/src/fex-xtajit64"
if not (FEX_SRC / "Source/Windows/Common/CPUFeatures.cpp").is_file():
    raise SystemExit(f"FAIL: FEX source not found at {FEX_SRC} (tools/src.sh fex-xtajit64)")

BUILD_SH = (ROOT / "tools/build-xtajit64.sh").read_text()
assert "-DCMAKE_DISABLE_FIND_PACKAGE_fmt=ON" in BUILD_SH

cpu = (FEX_SRC / "Source/Windows/Common/CPUFeatures.cpp").read_text()
assert 'AppleOpt[0] == \'1\'' in cpu, "Apple features must be opt-in default OFF"
assert "SupportsCSSC = Has(\"CSSC\", '1');" in cpu
assert "SupportsFRINTTS = Has(\"FRINTTS\", '1');" in cpu
assert "SupportsRPRES = Has(\"RPRES\", '1');" in cpu

inv = (FEX_SRC / "Source/Windows/Common/InvalidationTracker.cpp").read_text()
assert "MADEIRA_FEX_SMC_HOST_GRANULE" in inv
assert "~uint64_t {0x3FFF}" in inv

core = (FEX_SRC / "FEXCore/Source/Interface/Core/Core.cpp").read_text()
assert "MADEIRA_FEX_PARK_RIP" in core
assert "str x18, [sp, #-16]!" in core and "ldr x18, [sp], #16" in core

print("PASS: all 3 PR #95 FEX changes verified (opt-in defaults, stack-safe x18)")
