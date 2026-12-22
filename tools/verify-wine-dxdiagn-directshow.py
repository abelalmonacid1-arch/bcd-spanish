#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Russell Barton
# Modified by BCD 2026-12-22: the check of the built DLL only; the change itself is a commit of the Wine fork.
"""Check a built dxdiagn-optin.dll (the Wine fork: the DxDiag provider initialises without DirectShow's device enumerator).

Usage:
  verify-wine-dxdiagn-directshow.py DLL    an ARM64EC/AMD64 PE that carries the marker
"""
import os
import struct
import sys
MARKER = "dxdiagn-directshow-v1 madeira-bcd"
def verify(path):
    d = open(path, "rb").read()
    if d[:2] != b"MZ":
        sys.exit("verify: %s is not a PE image" % path)
    pe = struct.unpack_from("<I", d, 0x3c)[0]
    machine = struct.unpack_from("<H", d, pe + 4)[0]
    bad = []
    if MARKER.encode() not in d:
        bad.append("no '%s' string: not built from the patched tree" % MARKER)
    if machine not in (0xaa64, 0x8664):
        bad.append("machine %#x is neither ARM64 nor AMD64 (ARM64EC images carry 0x8664 or 0xaa64)" % machine)
    if bad:
        sys.exit("verify %s:\n  %s" % (path, "\n  ".join(bad)))
    print("verify %s: DirectShow patch present" % path)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        verify(sys.argv[1])
    else:
        sys.exit(__doc__)
