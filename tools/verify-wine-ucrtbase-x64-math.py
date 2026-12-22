#!/usr/bin/env python3
# Modified by BCD 2026-12-22: the check of the built DLL only; the change itself is a commit of the Wine fork.
"""Check a built ucrtbase-x64math.dll (branch bcd/wine12-pe-ucrtbase-x64-math of the Wine fork: floor, _o_floor, sqrt and _o_sqrt as x64 bodies).

Usage:
  verify-wine-ucrtbase-x64-math.py DLL    the four exports point into X64 code ranges and start with the expected bytes
"""
import os
import struct
import sys
FLOOR_BYTES = bytes.fromhex("660f3a0bc009" "c3")
SQRT_BYTES = bytes.fromhex("660f57c9" "660f2ec1" "7205" "f20f51c0" "c3" "e9")
EXPORTS = {"floor": FLOOR_BYTES, "_o_floor": FLOOR_BYTES, "sqrt": SQRT_BYTES, "_o_sqrt": SQRT_BYTES}
def pe_sections(d):
    pe = struct.unpack_from("<I", d, 0x3c)[0]
    nsec = struct.unpack_from("<H", d, pe + 6)[0]
    optsz = struct.unpack_from("<H", d, pe + 20)[0]
    opt = pe + 24
    secs = []
    for i in range(nsec):
        s = opt + optsz + 40 * i
        vsz, va, rsz, raw = struct.unpack_from("<IIII", d, s + 8)
        secs.append((va, max(vsz, rsz), raw))
    return pe, opt, secs
def rva_to_off(secs, rva):
    for va, size, raw in secs:
        if va <= rva < va + size:
            return rva - va + raw
    raise ValueError("rva %#x outside the sections" % rva)
def verify(path):
    d = open(path, "rb").read()
    pe, opt, secs = pe_sections(d)
    if struct.unpack_from("<H", d, opt)[0] != 0x20b:
        sys.exit("verify: not a PE32+ image")
    ddir = opt + 112
    exp_rva = struct.unpack_from("<I", d, ddir)[0]
    cfg_rva, cfg_size = struct.unpack_from("<II", d, ddir + 10 * 8)
    e = rva_to_off(secs, exp_rva)
    nfun, nnames, afun, anames, aords = struct.unpack_from("<IIIII", d, e + 20)
    exports = {}
    for i in range(nnames):
        no = rva_to_off(secs, struct.unpack_from("<I", d, rva_to_off(secs, anames) + 4 * i)[0])
        name = d[no:d.index(b"\0", no)].decode("latin-1")
        o = struct.unpack_from("<H", d, rva_to_off(secs, aords) + 2 * i)[0]
        exports[name] = struct.unpack_from("<I", d, rva_to_off(secs, afun) + 4 * o)[0]
    # IMAGE_LOAD_CONFIG_DIRECTORY64.CHPEMetadataPointer at 0xC8; the metadata's
    # CodeMap RVA and count at +4 and +8, entries (StartOffset | type, Length)
    if cfg_size <= 0xC8:
        sys.exit("verify: no CHPE metadata (load config too small)")
    image_base = struct.unpack_from("<Q", d, opt + 24)[0]
    chpe = struct.unpack_from("<Q", d, rva_to_off(secs, cfg_rva) + 0xC8)[0] - image_base
    m = rva_to_off(secs, chpe)
    cm_rva, cm_n = struct.unpack_from("<II", d, m + 4)
    ranges = []
    for i in range(cm_n):
        start, length = struct.unpack_from("<II", d, rva_to_off(secs, cm_rva) + 8 * i)
        ranges.append((start & ~3, length, start & 3))
    bad = []
    for name, body in EXPORTS.items():
        rva = exports.get(name)
        if rva is None:
            bad.append("%s: not exported" % name); continue
        kind = [k for s, l, k in ranges if s <= rva < s + l]
        if kind != [2]:
            bad.append("%s: rva %#x is not in an X64 code range (%s)" % (name, rva, kind)); continue
        got = d[rva_to_off(secs, rva):rva_to_off(secs, rva) + len(body)]
        if got != body:
            bad.append("%s: body %s, expected %s" % (name, got.hex(), body.hex()))
    if bad:
        sys.exit("verify %s:\n  %s" % (path, "\n  ".join(bad)))
    print("verify %s: floor, _o_floor, sqrt and _o_sqrt are x64 bodies in X64 code ranges" % path)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        verify(sys.argv[1])
    else:
        sys.exit(__doc__)
