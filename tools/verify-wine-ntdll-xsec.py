#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 mckenna654 (the C code that this script writes into Wine: thebcd69/bcd-wine#1 and thebcd69/bcd-games#4, signed off,
#   LGPL-2.1-or-later; used under the ordinary GPL as LGPL-2.1 section 3 permits, like the rest of the Wine copy)
# Copyright 2026 thebcd69 (BCD) (this script and the changes to that C code)
# Modified by BCD (thebcd69), 2026-10-24: ported behind the opt-in ntdll-xsec.dll variant (anchored edits, executable regions only, marker, verify).
# Not BCD Material: LICENSE-BCD.md section 1 keeps the other author's header and licence on a file that mixes in their text.
# Modified by BCD 2026-12-22: the check of the built DLL only; the change itself is a commit of the Wine fork.
"""Check a built ntdll-xsec.dll (branch bcd/wine12-pe-ntdll-xsec of the Wine fork: executable section views and two code-probe recoveries).

Usage:
  verify-wine-ntdll-xsec.py DLL [STOCK]    an ARM64EC image with the marker and log strings, RtlPcToFileHeader's trampoline still
      fits after its section; with STOCK, the export names are exactly the shipped ntdll.dll's
"""
import importlib.util
import os
import struct
import sys
MARKER = b"madeira-ntdll-xsec v1"
LOG_STRINGS = (b"[section-notify]", b"[ec-probe-fallback]", b"[ec-emulator-probe-fallback]")
FFS = bytes.fromhex("488bc448895820555de9")
EXIT_AFTER_BEGIN = 0xa0
def load_pe():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "verify-wine-ntdll-sync.py")
    spec = importlib.util.spec_from_file_location("ntdllsync_pe", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Pe
def verify(path, stock=None):
    Pe = load_pe()
    img = Pe(path)
    bad = []
    exps = img.exports()
    ranges = img.code_map()
    # an ARM64EC image says AMD64 in its header and carries a CHPE code map
    if img.machine != 0x8664 or not any(k == 1 for s, l, k in ranges):
        bad.append("not an ARM64EC image (machine %#x, code map %s)" % (img.machine, ranges))
    if MARKER not in img.d:
        bad.append("marker %r missing" % MARKER.decode())
    for s in LOG_STRINGS:
        if s not in img.d:
            bad.append("log string %r missing" % s.decode())
    # The code-probe recovery in arm64x_check_call rests on two labels in its assembly: probe_begin at the `ldr x16, [x11]` that reads the
    # target (tst x11,#15; b.ne; ldr), probe_end at .Lexit (mov x9,x11; mov x11,x10; ret), 0xa0 bytes later. The labels are not exported, so
    # this finds both instruction sequences in the code and requires each once, exactly 0xa0 bytes apart (the shipped ntdll.dll has them so).
    words = struct.unpack_from("<%dI" % (len(img.d) // 4), img.d, 0)
    begins = [i * 4 for i in range(len(words) - 2)
              if words[i] == 0xf2400d7f and (words[i + 1] & 0xff00001f) == 0x54000001 and words[i + 2] == 0xf9400170]
    exits = [i * 4 for i in range(len(words) - 2) if words[i:i + 3] == (0xaa0b03e9, 0xaa0a03eb, 0xd65f03c0)]
    if len(begins) != 1 or len(exits) != 1:
        bad.append("probe sequences: %d `tst x11,#15; b.ne; ldr x16,[x11]` and %d `.Lexit` triples (one of each expected)" % (len(begins), len(exits)))
    elif exits[0] - (begins[0] + 8) != EXIT_AFTER_BEGIN or (words[exits[0] // 4 - 1] >> 26) != 5:
        bad.append("the probe `ldr x16,[x11]` at file %#x and .Lexit at %#x are %#x bytes apart (%#x expected), or no branch precedes .Lexit"
                   % (begins[0] + 8, exits[0], exits[0] - (begins[0] + 8), EXIT_AFTER_BEGIN))
    # ios_patch_rtl_pc_to_file_header (virtual_ios.c) puts a 48-byte trampoline 16 bytes past the 16-aligned end of the
    # section that holds the function, inside that section's last 16 KB page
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
        if missing or extra:
            bad.append("exports differ from %s: missing %s, extra %s" % (stock, missing[:8], extra[:8]))
    if bad:
        sys.exit("verify %s:\n  %s" % (path, "\n  ".join(bad)))
    print("verify %s: ARM64EC image, marker and the three log strings present, RtlPcToFileHeader's trampoline fits%s"
          % (path, ", exports = the stock set" if stock else ""))


if __name__ == "__main__":
    if len(sys.argv) in (2, 3) and not sys.argv[1].startswith("-"):
        verify(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)
    else:
        sys.exit(__doc__)
