#!/usr/bin/env python3
# Modified by BCD 2026-12-22: the check of the built DLL only; the change itself is a commit of the Wine fork.
"""Check a built ntdll-sync.dll (branch bcd/wine12-pe-ntdll-sync of the Wine fork: cheaper SRW locks and critical sections).

Usage:
  verify-wine-ntdll-sync.py DLL [STOCK]    the nine exports are the x64 bodies in X64 code ranges, no word of them looks like an
      x18 access, RtlPcToFileHeader's trampoline still fits after .text, the marker and madeira_sync_x64_off are there; with
      STOCK, the export names are the shipped ntdll.dll's plus madeira_sync_x64_off
  verify-wine-ntdll-sync.py --same-as A B    A and B are the same image apart from their time stamps
"""
import os
import struct
import sys
MARKER = b"madeira-ntdll-sync v1"
FLAG = "madeira_sync_x64_off"
FFS = bytes.fromhex("488bc448895820555de9")
X64_BODIES = {
    "RtlTryAcquireSRWLockExclusive":
        "833drrrrrrrr00 7520 8b01 a90000ffff 7514 89c2 81ca01000100 f00fb111 75eb b801000000 c3 31c0 c3"
        " e9rrrrrrrr",
    "RtlTryAcquireSRWLockShared":
        "833drrrrrrrr00 751e 8b01 a9ffff0000 7512 8d9000000100 f00fb111 75ed b801000000 c3 31c0 c3"
        " e9rrrrrrrr",
    "RtlAcquireSRWLockExclusive":
        "833drrrrrrrr00 750e 31c0 ba01000100 f00fb111 7501 c3 e9rrrrrrrr",
    "RtlAcquireSRWLockShared":
        "833drrrrrrrr00 7516 8b01 a9ffff0000 750d 8d9000000100 f00fb111 75ed c3 e9rrrrrrrr",
    "RtlReleaseSRWLockExclusive":
        "833drrrrrrrr00 753b 8b01 a901000000 7432 89c2 81e2fe7f0000 7408 89c2 81e2feff0000"
        " f00fb111 75e1 85d2 7508 a900800000 750a c3 4883c102 e9rrrrrrrr e9rrrrrrrr e9rrrrrrrr",
    "RtlReleaseSRWLockShared":
        "833drrrrrrrr00 7536 8b01 a901000000 752d 3d00000100 7226 8d900000ffff f00fb111 75e6"
        " 81fa00000100 7308 f7c2fe7f0000 7501 c3 4883c102 e9rrrrrrrr e9rrrrrrrr",
    "RtlEnterCriticalSection":
        "833drrrrrrrr00 753c b8ffffffff 31d2 f00fb15108 7516 658b042548000000 48894110 c7410c01000000"
        " 31c0 c3 658b042548000000 48394110 750a f0ff4108 ff410c 31c0 c3 e9rrrrrrrr",
    "RtlTryEnterCriticalSection":
        "833drrrrrrrr00 7545 b8ffffffff 31d2 f00fb15108 7519 658b042548000000 48894110 c7410c01000000"
        " b801000000 c3 658b042548000000 48394110 750d f0ff4108 ff410c b801000000 c3 31c0 c3 e9rrrrrrrr",
    "RtlLeaveCriticalSection":
        "833drrrrrrrr00 754b 8b410c 83f801 7c43 752a 83790800 753b 488b5110 c7410c00000000"
        " 48c7411000000000 31c0 41b8ffffffff f0440fb14108 750d c3 ffc8 89410c f0ff4908 31c0 c3"
        " 48895110 c7410c01000000 e9rrrrrrrr",
}
def body_pattern(name):
    """(bytes, mask) of an x64 body: mask 0 where the linker writes a rel32."""
    h = X64_BODIES[name].replace(" ", "")
    data, mask = bytearray(), bytearray()
    for i in range(0, len(h), 2):
        pair = h[i:i + 2]
        if pair == "rr":
            data.append(0); mask.append(0)
        else:
            data.append(int(pair, 16)); mask.append(1)
    return bytes(data), bytes(mask)
class Pe:
    def __init__(self, path):
        self.path = path
        self.d = d = open(path, "rb").read()
        if d[:2] != b"MZ":
            sys.exit("%s: not a PE image" % path)
        self.pe = pe = struct.unpack_from("<I", d, 0x3c)[0]
        if d[pe:pe + 4] != b"PE\0\0":
            sys.exit("%s: not a PE image" % path)
        self.machine, nsec = struct.unpack_from("<HH", d, pe + 4)
        optsz = struct.unpack_from("<H", d, pe + 20)[0]
        self.opt = opt = pe + 24
        if struct.unpack_from("<H", d, opt)[0] != 0x20b:
            sys.exit("%s: not a PE32+ image" % path)
        self.image_base = struct.unpack_from("<Q", d, opt + 24)[0]
        self.size_of_image = struct.unpack_from("<I", d, opt + 56)[0]
        ndirs = struct.unpack_from("<I", d, opt + 108)[0]
        self.dirs = [struct.unpack_from("<II", d, opt + 112 + 8 * i) for i in range(ndirs)]
        self.secs = []
        for i in range(nsec):
            s = opt + optsz + 40 * i
            name = d[s:s + 8].rstrip(b"\0").decode("latin-1")
            vsz, va, rsz, raw = struct.unpack_from("<IIII", d, s + 8)
            ch = struct.unpack_from("<I", d, s + 36)[0]
            self.secs.append((name, va, vsz, raw, rsz, ch))

    def off(self, rva):
        for name, va, vsz, raw, rsz, ch in self.secs:
            if va <= rva < va + max(vsz, rsz):
                return rva - va + raw
        raise ValueError("rva %#x outside the sections" % rva)

    def section_of(self, rva):
        for sec in self.secs:
            if sec[1] <= rva < sec[1] + max(sec[2], sec[4]):
                return sec
        return None

    def cstr(self, rva):
        o = self.off(rva)
        return self.d[o:self.d.index(b"\0", o)].decode("latin-1")

    def exports(self):
        rva, size = self.dirs[0]
        e = self.off(rva)
        nfun, nnames, afun, anames, aords = struct.unpack_from("<IIIII", self.d, e + 20)
        out = {}
        for i in range(nnames):
            name = self.cstr(struct.unpack_from("<I", self.d, self.off(anames) + 4 * i)[0])
            o = struct.unpack_from("<H", self.d, self.off(aords) + 2 * i)[0]
            out[name] = struct.unpack_from("<I", self.d, self.off(afun) + 4 * o)[0]
        return out

    def code_map(self):
        """CHPE code map: [(start, length, kind)], kind 0 ARM64, 1 ARM64EC, 2 X64."""
        cfg_rva, cfg_size = self.dirs[10]
        if cfg_size <= 0xC8:
            return []
        chpe = struct.unpack_from("<Q", self.d, self.off(cfg_rva) + 0xC8)[0] - self.image_base
        m = self.off(chpe)
        cm_rva, cm_n = struct.unpack_from("<II", self.d, m + 4)
        out = []
        for i in range(cm_n):
            start, length = struct.unpack_from("<II", self.d, self.off(cm_rva) + 8 * i)
            out.append((start & ~3, length, start & 3))
        return out

    def timestamp_offsets(self):
        """File offsets of the 4-byte time stamps: COFF header and each debug directory entry."""
        offs = [self.pe + 8]
        if len(self.dirs) > 6 and self.dirs[6][1]:
            rva, size = self.dirs[6]
            o = self.off(rva)
            for k in range(size // 28):
                offs.append(o + 28 * k + 4)
        return offs
def x18_role(insn):
    """build/ntdll-unix/virtual_ios.c ios_insn_x18_role: would the x18 patcher,
    which walks all of .text including its X64 ranges, rewrite this word?"""
    rn, rm, rt2 = (insn >> 5) & 0x1f, (insn >> 16) & 0x1f, (insn >> 10) & 0x1f
    if 18 not in (rn, rm, rt2):
        return 0
    top8, top11 = insn >> 24, insn >> 21
    if (top8 & 0x3F) in (0x39, 0x3D) and rn == 18:
        return 1
    if (top11 & 0x1F9) == 0x1C1 and ((insn >> 10) & 3) == 2:
        if rn == 18:
            return 1
        if rm == 18:
            return 2
    if (top11 & 0x3E7) == 0x1C0 and rn == 18:
        return 1
    if (top8 & 0x3E) in (0x28, 0x2C):
        if rn == 18:
            return 1
        if rt2 == 18:
            return 3
    if (top11 & 0x7FF) in (0x150, 0x550) and rm == 18:
        return 2
    if (top8 & 0x1F) == 0x11 and rn == 18:
        return 1
    if (top8 & 0x1F) == 0x0B:
        if rn == 18:
            return 1
        if rm == 18:
            return 2
    return 0
def verify(path, stock=None):
    img = Pe(path)
    bad = []
    exps = img.exports()
    ranges = img.code_map()
    # an ARM64EC image says AMD64 in its header and carries a CHPE code map
    if img.machine != 0x8664 or not any(k == 1 for s, l, k in ranges):
        bad.append("not an ARM64EC image (machine %#x, code map %s)" % (img.machine, ranges))
    text = max((s for s in img.secs if s[5] & 0x20000000), key=lambda s: s[2])
    for name in X64_BODIES:
        rva = exps.get(name)
        if rva is None:
            bad.append("%s: not exported" % name)
            continue
        kind = [k for s, l, k in ranges if s <= rva < s + l]
        if kind != [2]:
            bad.append("%s: rva %#x is not in an X64 code range (%s)" % (name, rva, kind))
            continue
        want, mask = body_pattern(name)
        got = img.d[img.off(rva):img.off(rva) + len(want)]
        if any(m and g != w for g, w, m in zip(got, want, mask)) or len(got) != len(want):
            bad.append("%s: body %s does not match %s" % (name, got.hex(), X64_BODIES[name]))
            continue
        # every 4-byte word the x18 patcher reads over the body (functions are
        # 16-byte aligned, .text is 64 KB aligned) up to the next 16-byte boundary
        if text[1] <= rva < text[1] + text[2]:
            end = (rva + len(want) + 15) & ~15
            for w in range(rva & ~3, end, 4):
                insn = struct.unpack_from("<I", img.d, img.off(w))[0]
                if x18_role(insn):
                    bad.append("%s: word %08x at rva %#x looks like an x18 access to the x18 patcher"
                               % (name, insn, w))
    flag = exps.get(FLAG)
    if flag is None:
        bad.append("%s: not exported" % FLAG)
    else:
        sec = img.section_of(flag)
        if not sec or not sec[5] & 0x80000000:
            bad.append("%s: rva %#x is not in a writable section" % (FLAG, flag))
    if MARKER not in img.d:
        bad.append("marker %r missing" % MARKER.decode())
    # ios_patch_rtl_pc_to_file_header (virtual_ios.c) puts a 48-byte trampoline
    # 16 bytes past the 16-aligned end of the section that holds the function,
    # inside that section's last 16 KB page
    pc2fh = exps.get("RtlPcToFileHeader")
    if pc2fh is not None:
        o = img.off(pc2fh)   # the export is the fast-forward sequence; follow its jmp
        if img.d[o:o + 10] == FFS:
            pc2fh = pc2fh + 14 + struct.unpack_from("<i", img.d, o + 10)[0]
        else:
            pc2fh = None
    sec = img.section_of(pc2fh) if pc2fh is not None else None
    if not sec:
        bad.append("RtlPcToFileHeader: not found")
    else:
        lo = ((sec[1] + sec[2] + 15) & ~15) + 16
        hi = (sec[1] + sec[2] + 0x3fff) & ~0x3fff
        nxt = min([s[1] for s in img.secs if s[1] > sec[1]] + [img.size_of_image])
        if hi > nxt:
            hi = nxt
        if lo + 48 > hi:
            bad.append("no room for the RtlPcToFileHeader trampoline after %s (%#x..%#x)" % (sec[0], lo, hi))
    if stock:
        ref = Pe(stock).exports()
        extra = sorted(set(exps) - set(ref))
        missing = sorted(set(ref) - set(exps))
        if missing or extra != [FLAG]:
            bad.append("exports differ from %s: missing %s, extra %s" % (stock, missing[:8], extra[:8]))
    if bad:
        sys.exit("verify %s:\n  %s" % (path, "\n  ".join(bad)))
    print("verify %s: the nine SRW and critical-section exports are the x64 bodies in X64 code ranges, no x18-looking word, "
          "RtlPcToFileHeader's trampoline fits, %s exported, marker present%s"
          % (path, FLAG, ", exports = the stock set + " + FLAG if stock else ""))
def same_as(a, b):
    pa, pb = Pe(a), Pe(b)
    da, db = bytearray(pa.d), bytearray(pb.d)
    if len(da) != len(db):
        sys.exit("same-as: %s is %d bytes, %s %d" % (a, len(da), b, len(db)))
    for img, buf in ((pa, da), (pb, db)):
        for o in img.timestamp_offsets():
            buf[o:o + 4] = b"\0\0\0\0"
    if da != db:
        n = sum(1 for x, y in zip(da, db) if x != y)
        first = next(i for i, (x, y) in enumerate(zip(da, db)) if x != y)
        sys.exit("same-as: %s and %s differ in %d bytes beyond their time stamps (first at %#x)" % (a, b, n, first))
    print("same-as: %s and %s are identical apart from their time stamps" % (a, b))


if __name__ == "__main__":
    if len(sys.argv) in (2, 3) and not sys.argv[1].startswith("-"):
        verify(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)
    elif len(sys.argv) == 4 and sys.argv[1] == "--same-as":
        same_as(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)
