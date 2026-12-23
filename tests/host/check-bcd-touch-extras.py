#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Portions copyright 2026 sky9662: touch acceleration from bcd-games #72, GPL-3.0-only, adapted by BCD on 2026-12-02.
"""Aim mode, touch gestures and the Apple Pencil as a mouse (round 604): what a finger or a Pencil on the game does beyond the pointer setting.

  - Aim mode: a part of the screen where a finger turns the camera as a mouse does (the right half, the left half, or anywhere no
    touch control is); speed, up-and-down share, invert, and "a tap is a click". Whole mouse counts through the controller
    right-stick mouse's exit, fractions carried.
  - Touch gestures: a tap with two, three or four fingers, a swipe with two or three, a pinch in or out, each bound to one thing
    BCD can do (a key, Alt+Tab, a click, the wheel, BCD's menu, the key bar, a press of a controller button).
  - The Apple Pencil: its tip puts the pointer exactly where it touches, hovering moves it without a click, a squeeze or a double tap
    clicks.
All three are per game, off until the player turns them on. MetalBackedView hands each batch of touches to BCDTouchExtras.filter
first; with all three off that is one static flag.

  check-bcd-touch-extras.py [--require-swift]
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
base = ["BCDKeyNames.swift", "BCDExtraKeys.swift", "BCDTurbo.swift", "BCDInputPrefs.swift"]
k.harness("aim mode", ["BCDTouchAcceleration.swift", "BCDAimZone.swift"], "bcd_aim_checks.swift")
k.harness("the touch gestures", base + ["BCDInputActions.swift", "BCDGestureMap.swift"], "bcd_gestures_checks.swift")
k.harness("the Apple Pencil", ["BCDPencil.swift"], "bcd_pencil_checks.swift")
k.finish("aim mode, touch gestures and the Apple Pencil")
