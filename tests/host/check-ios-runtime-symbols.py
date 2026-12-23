#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The parts of the check of the app against older iOS runtimes: the export-trie walk and the library names.

tools/check-ios-runtime-symbols.py checks every system import of the app's Mach-O files against the dyld shared caches of older
iOS simulator runtimes, read by tools/dyld_cache_exports.py.
"""
import importlib.util
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + ("" if cond or not detail else "\n     " + str(detail)[:2000]))
    ok = ok and bool(cond)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    spec.loader.exec_module(m)
    return m


dce = load("dyld_cache_exports", R / "tools/dyld_cache_exports.py")


# A trie with _a, _b and _bc: root(0 terminal, 2 edges) -> "_a" node A (terminal), "_b" node B (terminal, 1 edge "c" -> node C).
root = b"\x00\x02" + b"_a\x00" + b"\x0a" + b"_b\x00" + b"\x0e"     # 10 bytes: nodes start at 10
node_a = b"\x02\x00\x00\x00"                                          # at 10: terminal size 2 (flags 0, address 0), no children
node_b = b"\x02\x00\x00\x01" + b"c\x00" + b"\x15"                     # at 14: terminal, 1 edge "c" -> 21
node_c = b"\x02\x00\x00\x00"                                          # at 21
trie = root + node_a + node_b + node_c
src = (R / "tools/dyld_cache_exports.py").read_text()
start = src.index("            stack = [(0, b\"\")]")
loop = src[start:src.index("        self._cache[install] = (frozenset(names), tuple(reexports))")]
ns = {"uleb": dce.uleb, "data": trie, "names": set()}
exec("def _f(data, names):\n" + "\n".join(l[8:] for l in loop.splitlines()) + "\n    return names\n", ns)
got = ns["_f"](trie, set())
check("the cache reader's trie walk finds every terminal name, through nested edges", got == {"_a", "_b", "_bc"}, got)

crs = load("crs", R / "tools/check-ios-runtime-symbols.py")
check("install paths map to the names dyld_info prints",
      [crs.leaf(p) for p in ("/usr/lib/libSystem.B.dylib", "/usr/lib/libc++.1.dylib", "/usr/lib/libobjc.A.dylib",
                             "/System/Library/Frameworks/SwiftUI.framework/SwiftUI", "/usr/lib/swift/libswift_Concurrency.dylib",
                             "/System/Library/Frameworks/IOKit.framework/Versions/A/IOKit")]
      == ["libSystem", "libc++", "libobjc", "SwiftUI", "libswift_Concurrency", "IOKit"])

print("PASS: older iOS runtimes" if ok else "FAILED: older iOS runtimes")
sys.exit(0 if ok else 1)
