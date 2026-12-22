#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
# Modified by BCD 2026-12-22: the check of the built DLL only; the change itself is a commit of the Wine fork.
"""Check a built combase-optin.dll (branch bcd/wine12-pe-combase-implicit-mta of the Wine fork: a thread with no COM state joins an implicit MTA).

Usage:
  verify-wine-combase-implicit-mta.py DLL SHIPPED    it carries the marker, is the same machine type, and exports exactly the
      shipped combase.dll's names
"""
import os
import struct
import sys
MARKER = "combase-implicit-mta-v1 madeira-bcd"
def pe_exports(path):
    d = open(path, "rb").read()
    if d[:2] != b"MZ":
        sys.exit("verify: %s is not a PE image" % path)
    pe = struct.unpack_from("<I", d, 0x3c)[0]
    machine, nsec = struct.unpack_from("<HH", d, pe + 4)
    optsz = struct.unpack_from("<H", d, pe + 20)[0]
    opt = pe + 24
    secs = []
    for i in range(nsec):
        s = opt + optsz + 40 * i
        vsz, va, rsz, raw = struct.unpack_from("<IIII", d, s + 8)
        secs.append((va, max(vsz, rsz), raw))

    def off(rva):
        for va, size, raw in secs:
            if va <= rva < va + size:
                return rva - va + raw
        raise ValueError("rva %#x outside the sections" % rva)

    exp_rva = struct.unpack_from("<I", d, opt + 112)[0]
    e = off(exp_rva)
    nnames, anames = struct.unpack_from("<I", d, e + 24)[0], struct.unpack_from("<I", d, e + 32)[0]
    names = set()
    for i in range(nnames):
        no = off(struct.unpack_from("<I", d, off(anames) + 4 * i)[0])
        names.add(d[no:d.index(b"\0", no)].decode("latin-1"))
    return d, machine, names
def verify(path, shipped):
    d, machine, names = pe_exports(path)
    _, smachine, snames = pe_exports(shipped)
    bad = []
    if MARKER.encode() not in d:
        bad.append("no '%s' string: not built from the patched tree" % MARKER)
    if MARKER.encode() in open(shipped, "rb").read():
        bad.append("the shipped combase.dll carries the marker: it was built from a patched tree")
    if machine != smachine:
        bad.append("machine %#x, the shipped combase.dll's is %#x" % (machine, smachine))
    if names != snames:
        bad.append("exports differ from the shipped combase.dll: only here %s, only there %s"
                   % (sorted(names - snames)[:8], sorted(snames - names)[:8]))
    if bad:
        sys.exit("verify %s:\n  %s" % (path, "\n  ".join(bad)))
    print("verify %s: implicit MTA present, the %d exports of %s" % (path, len(names), shipped))


if __name__ == "__main__":
    if len(sys.argv) == 3:
        verify(sys.argv[1], sys.argv[2])
    else:
        sys.exit(__doc__)
