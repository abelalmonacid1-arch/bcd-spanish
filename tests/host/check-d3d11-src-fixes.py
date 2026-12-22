#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Direct3D 10/11 fixes d3d11-src.dll carries are in the dxmt-d3d11-src variant (build/pins.txt) and wired into
tools/build-d3d11-dll.sh; no Wine runs, nothing is compiled.

Three of them never reached a 64-bit DLL before d3d11-src.dll: the short-constant-buffer and 16-bit index fixes (dxmt 1b4f3dc keeps
them inside `#if defined(__i386__)`), the tiny fullscreen window (util; the i386 build uses wsi_window_win32.cpp) and the opt-in fault
report (its reader is #ifndef __i386__). The variant's sources carry every marker BCD_PATCHES names in the build script, the
[idx-align], [vb-align], [dxmt-shaders], [wsi-fullscreen] and [fault-enc] markers, the 25 i386 gates of dxmt 1b4f3dc opened, and the
[dxmt-shaders] switch (upstream's embedded library without MADEIRA_DXMT_FRESH=1); dxmt-base, which the recipe DLL is built from, keeps
the 25 gates closed and carries none of the other markers. Then the wiring of the build script: d3d11-src.dll compiles and links the variant's util and DXMT core and the
recipe DLL dxmt-base's, the markers are checked in the result and not in the recipe DLL, and DXMT's internal shaders are compiled from
the variant's dxmt_command.metal with the flags of DXMT's meson build and build/dxmt-ios/build.sh.

SKIP (exit 0) of the source checks when the build/src worktrees are not checked out (tools/src.sh dxmt-d3d11-src dxmt-base)."""
import pathlib
import re
import sys

R = pathlib.Path(__file__).resolve().parents[2]
V = R / "build/src/dxmt-d3d11-src/src"
D = R / "build/src/dxmt-base/src"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + ("" if cond or not detail else f": {detail}"))
    ok &= bool(cond)


sh = (R / "tools/build-d3d11-dll.sh").read_text()
m = re.search(r"\nBCD_PATCHES=\((.*?)\)\n", sh, re.S)
check("tools/build-d3d11-dll.sh has its BCD_PATCHES list", m is not None)
markers = re.findall(r'"[^"]+" "((?:[^"\\]|\\.)*)"', m.group(1)) if m else []
for marker in ("[wsi-fullscreen] a fullscreen swapchain", "[fault-enc] madeira-bcd frame ", "[cb-short] madeira-bcd #"):
    check(f"BCD_PATCHES has the marker {marker}", marker in markers)


def source_text(d):
    return "\n".join(p.read_text(errors="ignore") for p in d.rglob("*") if p.is_file() and p.suffix in (".cpp", ".hpp", ".h", ".c"))


GATE = "#if defined(__i386__)  /* madeira-bcd: 32-bit (i386) builds only, as the fork shipped it */"
OPEN = "#if 1  /* madeira-bcd: 32-bit (i386) builds only, as the fork shipped it; d3d11-src.dll: every architecture"
if not (V / "d3d11/d3d11_context_impl.cpp").is_file() or not (D / "d3d11/d3d11_context_impl.cpp").is_file():
    print(f"SKIP source checks: no worktrees at {V.parent} and {D.parent} (tools/src.sh dxmt-d3d11-src dxmt-base)")
else:
    text = source_text(V)
    base = source_text(D)
    plain = [mk.replace('\\"', '"') for mk in markers]
    missing = [mk for mk in plain if mk not in text]
    check("every BCD_PATCHES marker is in the variant's sources", not missing, str(missing))
    extra = ["[idx-align] madeira-bcd", "[vb-align] madeira-bcd slot", "[dxmt-shaders] madeira-bcd", "[wsi-fullscreen]",
             "[fault-enc] madeira-bcd frame "]
    for mk in extra:
        check(f"{mk} is in the variant's sources", mk in text)
    i386_only = ("[cb-short] madeira-bcd #", "[idx-align] madeira-bcd", "[vb-align] madeira-bcd slot")
    in_base = [mk for mk in plain + extra if mk in base and mk not in i386_only]
    check("dxmt-base (the recipe DLL's source) carries none of the other markers", not in_base, str(in_base))
    check("dxmt-base keeps the 25 i386 gates of dxmt 1b4f3dc closed", base.count(GATE) == 25)
    check("no i386 gate of dxmt 1b4f3dc is left in the variant, 25 are open", GATE not in text and text.count(OPEN) == 25)
    cmd = (V / "dxmt/dxmt_command.cpp").read_text()
    check("without MADEIRA_DXMT_FRESH=1 the embedded upstream library loads as before",
          'env::getEnvVar("MADEIRA_DXMT_FRESH") == "1"' in cmd
          and "else\n    library_ = device.newLibrary(dxmt_command, dxmt_command_len, error);" in cmd
          and "library_ = device.newLibrary(dxmt_command_fresh, dxmt_command_fresh_len, error);" in cmd)

# --- the build script ---
check("the build takes the variant's and the base's sources from build/pins.txt",
      'D="$(tools/src.sh dxmt-base)"' in sh and 'V="$(tools/src.sh dxmt-d3d11-src)"' in sh)
check("the recipe DLL compiles and links dxmt-base's util and DXMT core, d3d11-src.dll the variant's",
      'job "$D" "$U/$s" "$o" util; PLAIN_UTIL_OBJ+=("$o")' in sh
      and 'job "$V" "$V/src/util/$s" "$o" util; UTIL_OBJ+=("$o")' in sh
      and 'job "$D" "$X/$s.cpp" "$o" dxmt; PLAIN_DXMT_OBJ+=("$o")' in sh
      and 'job "$V" "$V/src/dxmt/$s.cpp" "$o" dxmt; DXMT_OBJ+=("$o")' in sh
      and '"$AR" csrDT "$OUT/plain/libutil.a" "${PLAIN_UTIL_OBJ[@]}"' in sh and '"$AR" csrDT "$OUT/libutil.a" "${UTIL_OBJ[@]}"' in sh
      and 'local util="${dxmt%/libdxmt.a}/libutil.a"' in sh and '-lwinemetal "$util" -lntdll' in sh
      and 'link_dll "$OUT/plain/d3d11.dll" "$OUT/plain/libdxmt.a" ' in sh and 'link_dll "$OUT/d3d11.dll" "$OUT/libdxmt.a" ' in sh)
check("every object includes the util headers of its own root (the variant's for d3d11-src.dll, $U for the recipe DLL)",
      'util)   inc=(-I"$root/src/util" "${INC_BASE[@]}") ;;' in sh and 'dxmt)   inc=(-I"$root/src/dxmt" -I"$root/src/util" "${INC_DXMT[@]}") ;;' in sh
      and '-I"$D/src/winemetal" -I"$root/src/util" "${INC_BASE[@]}" -I"$OUT/gen") ;;' in sh)
check("the result is checked for [idx-align] and [vb-align], and the recipe DLL must not have them",
      '"[idx-align] madeira-bcd" "[vb-align] madeira-bcd slot"' in sh
      and 'grep -aqF "$m" "$OUT/plain/d3d11.dll" && fail' in sh)
nat = (R / "build/dxmt-ios/build.sh").read_text()
check("DXMT's internal shaders are compiled from the variant with the native build's flags (-std=metal3.1, AIR target macOS 14)",
      'DXMT_METAL_STD="${DXMT_METAL_STD:-metal3.1}"' in sh and 'metal -std="$DXMT_METAL_STD" --target=air64-apple-macos14.0' in sh
      and '-o dxmt_command_fresh.air -c "$V/src/dxmt/dxmt_command.metal"' in sh
      and 'DXMT_METAL_STD="${DXMT_METAL_STD:-metal3.1}"' in nat and 'metal -std="$DXMT_METAL_STD" --target=air64-apple-macos14.0' in nat)
check("the [dxmt-shaders] switch is checked in the result and must not be in the recipe DLL",
      'grep -aqF "[dxmt-shaders] madeira-bcd" "$OUT/d3d11.dll" || fail' in sh
      and 'grep -aqF "[dxmt-shaders] madeira-bcd" "$OUT/plain/d3d11.dll" && fail' in sh)
print("PASS" if ok else "FAILED")
sys.exit(0 if ok else 1)
