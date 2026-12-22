#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Russell Barton
"""env.MADEIRA_OPTIN_DLLS = dxdiagn,ddraw: Wine's DxDiag provider for a 64-bit program; no Wine runs.

The prefix registers CLSID_DxDiagProvider at system32\\dxdiagn.dll, but only the 32-bit set had the DLL, so a 64-bit program's
CoCreateInstance failed (Far Cry 4's hardware detection, which then read a null result). dxdiagn ships as an opt-in DLL like
ddraw, which it imports. Without devenum.dll, which the 64-bit set does not ship, IDxDiagProvider::Initialize would fail on
its DirectShow section; the wine submodule's dlls/dxdiagn/provider.c lets that section fail softly.

Checks:
  1. in the wine submodule's dlls/dxdiagn/provider.c, a missing device enumerator or a failed enumeration in the DirectShow
     section returns S_OK with one ERR line each, the marker is defined once, and the file says it was modified;
  2. the Wine 12 PE build (build/wine12/modules.tsv) ships dxdiagn-optin.dll and ddraw-optin.dll, and build/verify-pe.sh
     verifies dxdiagn-optin.dll (tools/verify-wine-dxdiagn-directshow.py);
  3. a downloaded list may name dxdiagn; the catalog says to list it with ddraw; the farm baseline accepts its ddraw.dll
     import (resolved through the opt-in list); mk/checks.txt runs this check.
NOT covered: building the DLL, DxDiag's other sections, and a device run.
"""
from pathlib import Path
import os, sys

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)[:1500]) if detail and not cond else ""))
    ok = ok and bool(cond)


wine = Path(os.environ.get("WINE_SRC") or (root / "wine"))
marker = "dxdiagn-directshow-v1 madeira-bcd"

# 1. Wine's file
src = wine / "dlls/dxdiagn/provider.c"
if src.exists():
    patched = src.read_text()
    at = patched.index("static HRESULT build_directshowfilters_tree(IDxDiagContainerImpl_Container *node)")
    fn = patched[at:patched.index("\n}\n", at)]
    create = fn[fn.index("CoCreateInstance(&CLSID_SystemDeviceEnum"):]
    create = create[:create.index("\n    }\n")]
    tail = fn[fn.index("cleanup:"):]
    check("no device enumerator: one ERR line with the marker, then S_OK",
          create.count('ERR("[dxdiagn] madeira-bcd: no DirectShow device enumerator') == 1
          and "madeira_dxdiagn_marker" in create and create.rstrip().endswith("return S_OK;"))
    check("a failed enumeration keeps what it found: one ERR line, then S_OK; a success still returns hr",
          tail.count('ERR("[dxdiagn] madeira-bcd: DirectShow filter enumeration failed') == 1
          and "if (FAILED(hr))" in tail and "return S_OK;" in tail and tail.rstrip().endswith("return hr;"))
    check("the marker is defined once, kept by the linker", patched.count(
        'static const char madeira_dxdiagn_marker[] __attribute__((used)) = "%s";' % marker) == 1)
    check("the file says it was modified, under its own license", "Modified by BCD" in patched
          and patched.index("Modified by BCD") < patched.index('#include "dxdiag_private.h"'))
else:
    check("the pinned Wine tree has dlls/dxdiagn/provider.c (WINE_SRC)", False, str(src))

# 2. the build and the checks
rows = [l.split("\t") for l in (root / "build/wine12/modules.tsv").read_text().splitlines() if l and not l.startswith("#")]
want = [r[1] for r in rows if r[0] == "arm64ec" and r[1].endswith("-optin.dll")]
check("the arm64ec farm (build/wine12/modules.tsv) ships dxdiagn-optin.dll and ddraw-optin.dll",
      ["arm64ec", "dxdiagn-optin.dll", "dlls/dxdiagn/arm64ec-windows/dxdiagn.dll"] in rows
      and ["arm64ec", "ddraw-optin.dll", "dlls/ddraw/arm64ec-windows/ddraw.dll"] in rows, want)
wf = (root / "build/obj/build-definition.txt").read_text()
check("the build verifies the shipped dxdiagn-optin.dll",
      "python3 tools/verify-wine-dxdiagn-directshow.py app/Madeira/arm64ec-windows/dxdiagn-optin.dll" in wf)
check("mk/checks.txt runs this check", "python3 tests/host/check-dxdiagn-optin.py" in wf)

# 3. the list policy, the catalog and the farm baseline
pol = (root / "app/Madeira/GameRecommendationsList.swift").read_text()
case = pol[pol.index('case "MADEIRA_OPTIN_DLLS":'):]
case = case[:case.index("\n            case ")]
check("a downloaded list may name dxdiagn", '|| $0 == "dxdiagn"' in case and "sensapi, ddraw, dxdiagn, or msi" in case)
gen = (root / "build/tools/gen-config-catalog.py").read_text()
cat = (root / "app/Madeira/ConfigCatalog.generated.swift").read_text()
check("the catalog says to list dxdiagn with ddraw", "dxdiagn is Wine's DxDiag provider" in gen
      and "List it with ddraw, which it imports." in gen and "List it with ddraw, which it imports." in cat)
import json   # noqa: E402
base = json.loads((root / "tools/farm-baseline.json").read_text())
check("the farm baseline accepts dxdiagn-optin.dll's ddraw.dll import",
      base["farms"]["arm64ec-windows"]["staticGaps"].get("dxdiagn-optin.dll") == ["ddraw.dll"])
print("PASS: dxdiagn opt-in" if ok else "FAILED: dxdiagn opt-in")
sys.exit(0 if ok else 1)
