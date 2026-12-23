#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Radial menu (round 604): a button at the edge opens a ring of up to eight things round the thumb.

Per game, off until its player turns it on (the game page's Radial menu, the in-game menu's Controls). The slots name things BCD can do
for a game (BCDInputAction: a key, a combination such as Alt+Tab, a click, a turn of the wheel, BCD's menu, the iOS keyboard, the
key bar, a short press of a controller button); the same names bind the touch gestures. Slide to a slot and let go, or lift at once
and tap one.

  check-bcd-radial.py [--require-swift]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bcd_input_kit import Checks  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
k = Checks(args)

# ---- behaviour ------------------------------------------------------------------------------------------
k.harness("the radial menu", ["BCDKeyNames.swift", "BCDExtraKeys.swift", "BCDTurbo.swift", "BCDInputPrefs.swift", "BCDInputActions.swift", "BCDRadial.swift"], "bcd_radial_checks.swift")
k.finish("radial menu")
