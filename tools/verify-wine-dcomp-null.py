#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Modified by BCD 2026-12-22: the check of the built DLL only; the change itself is a commit of the Wine fork.
"""Check a built dcomp-optin.dll (the Wine fork: a DirectComposition device that keeps no tree and draws nothing).

Usage:
  verify-wine-dcomp-null.py DLL SHIPPED    the DLL carries the null compositor and exports the shipped dcomp.dll's names
"""
import importlib.util
import struct
import sys
from pathlib import Path
SAY = "[dcomp] madeira-bcd null compositor"
def verify(dll, shipped):
    spec = importlib.util.spec_from_file_location("kb", Path(__file__).resolve().parent / "verify-wine-kernelbase-fibertrace.py")
    kb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kb)
    d, machine, names = kb.pe_exports(dll)
    _, smachine, snames = kb.pe_exports(shipped)
    bad = []
    if SAY.encode() not in d:
        bad.append("no '%s' string: not built from the patched device.c" % SAY)
    if machine != smachine:
        bad.append("machine %#x, the shipped dcomp.dll's is %#x" % (machine, smachine))
    if names != snames:
        bad.append("exports differ from the shipped dcomp.dll: only here %s, only there %s" % (sorted(names - snames)[:8], sorted(snames - names)[:8]))
    if bad:
        sys.exit("verify %s:\n  %s" % (dll, "\n  ".join(bad)))
    print("verify %s: the null compositor, the %d exports of %s" % (dll, len(names), shipped))


if __name__ == "__main__":
    if len(sys.argv) == 3:
        verify(sys.argv[1], sys.argv[2])
    else:
        sys.exit(__doc__)
