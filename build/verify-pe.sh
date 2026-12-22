#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The PE DLLs the app needs are there and carry what they must (FEX's build markers, BCD's Direct3D 11 changes, the opt-in DLLs).
set -e
cd "$(dirname "${BASH_SOURCE[0]}")/.."
MISSING=""
for d in d3d11.dll dxgi.dll winemetal.dll d3d10core.dll; do
  [ -f "app/Madeira/aarch64-windows/$d" ] || MISSING="$MISSING aarch64/$d"
done
# srvcli.dll comes from the extra Wine DLL build: Microsoft Flight
# Simulator 2024's program does not load without it (build 534).
for d in d3d11.dll dxgi.dll winemetal.dll d3d12.dll madeira_d3d12.dll xtajit64.dll ntdll.dll srvcli.dll; do
  [ -f "app/Madeira/arm64ec-windows/$d" ] || MISSING="$MISSING arm64ec/$d"
done
if [ -n "$MISSING" ]; then
  echo "::error::PE DLLs missing from app/Madeira ::$MISSING"
  exit 1
fi
echo "::notice::all PE DLLs present"
# The ARM64EC source build permits a fallback on failure. This
# allocator change requires its rebuilt module before archiving.
python3 - <<'PYEOF'
from pathlib import Path
module = Path('app/Madeira/arm64ec-windows/xtajit64.dll').read_bytes()
if b'rpmalloc-span4 madeira-bcd' not in module:
    raise SystemExit('Required ARM64EC rpmalloc span4 module was not built; refusing the fallback IPA')
if b'branch-history-v1 madeira-bcd' not in module or b'IosGuestBranchTraceLayout' not in module:
    raise SystemExit('Required ARM64EC branch-history module was not built; refusing the fallback IPA')
if b'launcher-smc-v1 madeira-bcd' not in module:
    raise SystemExit('Required ARM64EC Launcher SMC module was not built; refusing the fallback IPA')
if b'smc-store-fastpath-v1 madeira-bcd' not in module:
    raise SystemExit('Required ARM64EC SMC store fast-path module was not built; refusing the fallback IPA')
if b'callret-elide-v1 madeira-bcd' not in module:
    raise SystemExit('Required ARM64EC call-ret elision module was not built; refusing the fallback IPA')
if b'ec-ret-v1 madeira-bcd' not in module:
    raise SystemExit('Required ARM64EC EC-return module was not built; refusing the fallback IPA')
if b'ec-bitmap-cache-v1 madeira-bcd' not in module:
    raise SystemExit('Required ARM64EC EC-bitmap cache module was not built; refusing the fallback IPA')
if b'ec-exit-lean-v1 madeira-bcd' not in module:
    raise SystemExit('Required ARM64EC lean JIT exit module was not built; refusing the fallback IPA')
if b'ec-exit-pool-v1 madeira-bcd' not in module:
    raise SystemExit('Required ARM64EC pool-target exit hint module was not built; refusing the fallback IPA')
if b'ec-ret-direct-v1 madeira-bcd' not in module:
    raise SystemExit('Required ARM64EC direct return module was not built; refusing the fallback IPA')
if b'callret-small-v1 madeira-bcd' not in module:
    raise SystemExit('Required ARM64EC small call-ret region module was not built; refusing the fallback IPA')
if b'[readfile-rwx] ARM64EC range history v2' not in module:
    raise SystemExit('Required ARM64EC ReadFile RWX range history v2 missing from xtajit64.dll')
if b'MADEIRA_WINE12_AVX_STATE' not in module:
    raise SystemExit('Required Wine 12 AVX state opt-in missing from xtajit64.dll')
if b'FEX_MADEIRA_HOST_CORES' not in module:
    raise SystemExit('Required FEX 2612.1 host cores probe missing from xtajit64.dll')
wow_mod = Path('app/Madeira/aarch64-windows/xtajit.dll').read_bytes()
if b'[va-profile] bcd12 verified the relocated WoW64 arena' not in wow_mod:
    raise SystemExit('Required Wine 12 WoW64 relocated arena handover missing from xtajit.dll')
print('ARM64EC + WoW64 FEX 2612.1 Wine 12 build markers verified')
PYEOF
# Verify the linked x64 entries; never silently ship a fallback DLL
# that accepts the option but lacks the required interop ABI.
D3D11_CHECK=app/Madeira/arm64ec-windows/d3d11.dll
if [ -f app/Madeira/arm64ec-windows/d3d11-src.dll ]; then
  D3D11_CHECK=app/Madeira/arm64ec-windows/d3d11-src.dll
fi
python3 tests/host/check-x64-graphics-entry.py \
  --factory app/Madeira/arm64ec-windows/dxgi-src.dll \
  --d3d12 app/Madeira/arm64ec-windows/madeira_d3d12.dll \
  --d3d11 "$D3D11_CHECK"
# Likewise tools/build-d3d11-dll.sh (env.MADEIRA_D3D11_SRC). Round 620: BCD's Direct3D 11
# patches reach a 64-bit game only through d3d11-src.dll, and recommended lists ask for it
# (F1 2020), so an IPA in which no 64-bit d3d11.dll carries them is refused.
NEED=""
# Round 624: Dark Souls III's [srv-getdesc] and WRC 9's [query-stuck] too (build 624's first IPA shipped a
# d3d11-src.dll without the second: tools/build-d3d11-dll.sh's BCD_PATCHES did not name it). Night round 2026-11-11: FIFA 23's
# [update-subresource-staging], Wesnoth's [swapchain-rotation], [dxmt-tex-limit] and Hatred's [view-ref] too.
# Round 660: LEGO City Undercover's [layer-format] too (BHZRNE, 536JZ2: a 64-bit game never had the 32-bit DLLs' fix).
# 2026-11-25 (owner's decision): the opt-in event-query parking too (tools/patch-dxmt-d11-query-park.py, [query-park]).
# 2026-11-15 (owner's decision): the short constant buffers and 16-bit index realignment the pin compiles for i386 only, the tiny
# fullscreen window and the opt-in fault report too (tools/patch-d3d11-src-all-arch.py, BCD_PATCHES).
for m in "[copy-structure-count] skipped #" "[rtv-fail] #" "[srv-getdesc] madeira-bcd #" "[query-stuck] madeira-bcd query=" "[query-park] madeira-bcd: " "[mesh-skip] ml870 " "[graphics-pso-skip] " "[update-subresource-staging] skipped #" "[dxmt-blend-state] CreateBlendState rejected a null descriptor" "[swapchain-rotation] madeira-bcd: SetRotation(" "[dxmt-tex-limit] CreateTexture2D refused " "[layer-format] madeira-bcd: back buffer format " "[view-ref] madeira-bcd #" "[lsfg] madeira-bcd " "[cb-short] madeira-bcd #" "[idx-align] madeira-bcd" "[wsi-fullscreen] a fullscreen swapchain" "[fault-enc] madeira-bcd frame " "[local-share-nomach] DeviceTexture: no mach port for a shared texture; sharing it within the process"; do
  LC_ALL=C grep -aqF "$m" app/Madeira/arm64ec-windows/d3d11.dll && continue
  [ -f app/Madeira/arm64ec-windows/d3d11-src.dll ] && LC_ALL=C grep -aqF "$m" app/Madeira/arm64ec-windows/d3d11-src.dll && continue
  NEED="$NEED \"$m\""
done
if [ -n "$NEED" ]; then
  echo "::error::no 64-bit d3d11.dll carries BCD's Direct3D 11 patches ($NEED): tools/build-d3d11-dll.sh did not ship d3d11-src.dll (see its step)"
  exit 1
fi
if [ -f app/Madeira/arm64ec-windows/d3d11-src.dll ]; then
  echo "::notice::d3d11-src.dll present ($(wc -c < app/Madeira/arm64ec-windows/d3d11-src.dll | tr -d ' ') bytes): env.MADEIRA_D3D11_SRC = 1 selects it"
elif LC_ALL=C grep -aqF "madeira-bcd: SwapDeviceContextState in use" app/Madeira/arm64ec-windows/d3d11.dll; then
  echo "::notice::no d3d11-src.dll: upstream's d3d11.dll carries SwapDeviceContextState itself (dxmt pin 2026-10-15 and later); env.MADEIRA_D3D11_SRC = 1 keeps it"
else
  echo "::warning::d3d11-src.dll missing: this IPA has only upstream's d3d11.dll (no SwapDeviceContextState); env.MADEIRA_D3D11_SRC = 1 does nothing"
fi
# 2026-11-15 (owner's decision): the fresh 64-bit DXMT set of env.MADEIRA_DXMT_FRESH = 1. An incomplete set is no error (the key
# then links nothing and every game keeps the committed DLLs), but it is said; so is a d3d11-src.dll without the internal
# shaders compiled from the pin.
FRESH_MISSING=""
for f in d3d11-src dxgi-src d3d10core-src winemetal-src; do
  [ -f "app/Madeira/arm64ec-windows/$f.dll" ] || FRESH_MISSING="$FRESH_MISSING $f.dll"
done
if [ -n "$FRESH_MISSING" ]; then
  echo "::warning::the fresh 64-bit DXMT set is incomplete (missing:$FRESH_MISSING): env.MADEIRA_DXMT_FRESH = 1 links nothing in this IPA"
elif ! LC_ALL=C grep -aqF "[dxmt-shaders] madeira-bcd" app/Madeira/arm64ec-windows/d3d11-src.dll; then
  echo "::warning::d3d11-src.dll has no [dxmt-shaders] switch: env.MADEIRA_DXMT_FRESH = 1 links the fresh set with upstream's internal shaders"
else
  echo "::notice::the fresh 64-bit DXMT set is complete (d3d11-src, dxgi-src, d3d10core-src, winemetal-src and the internal shaders compiled from the pin): env.MADEIRA_DXMT_FRESH = 1 selects it"
fi
# And tools/build-wine-extra-dlls.sh's ucrtbase-x64math.dll
# (env.MADEIRA_UCRT_X64_MATH): never ship one whose four exports are
# not the x64 bodies.
if [ -f app/Madeira/arm64ec-windows/ucrtbase-x64math.dll ]; then
  python3 tools/patch-wine-ucrtbase-x64-math.py --verify app/Madeira/arm64ec-windows/ucrtbase-x64math.dll
else
  echo "::warning::ucrtbase-x64math.dll missing: env.MADEIRA_UCRT_X64_MATH = 1 does nothing in this IPA"
fi
# And its kernelbase-fibertrace.dll (env.MADEIRA_FIBER_TRACE): never ship
# one without the trace or with other exports than the shipped kernelbase.dll.
if [ -f app/Madeira/arm64ec-windows/kernelbase-fibertrace.dll ]; then
  python3 tools/patch-wine-kernelbase-fibertrace.py --verify app/Madeira/arm64ec-windows/kernelbase-fibertrace.dll \
    app/Madeira/arm64ec-windows/kernelbase.dll
else
  echo "::warning::kernelbase-fibertrace.dll missing: env.MADEIRA_FIBER_TRACE = 1 does nothing in this IPA"
fi
# Wine 12 removed upstream devinst_table; setupapi-optin.dll is a verified local alias.
# And the ASF source of env.MADEIRA_OPTIN_DLLS = mfasfsrcsnk,wmvdecod,wmadmod (Resident Evil 2/7): never ship the
# handler without the winedmo patch (an unpatched one hands the game to the generic handler, which cannot read ASF).
if [ -f app/Madeira/arm64ec-windows/mfasfsrcsnk-optin.dll ]; then
  python3 tools/patch-wine-mfasfsrcsnk-winedmo.py --verify app/Madeira/arm64ec-windows/mfasfsrcsnk-optin.dll
else
  echo "::warning::mfasfsrcsnk-optin.dll missing: env.MADEIRA_OPTIN_DLLS = mfasfsrcsnk does nothing in this IPA"
fi
for d in winedmo.dll wmvdecod-optin.dll wmadmod-optin.dll; do
  [ -f "app/Madeira/arm64ec-windows/$d" ] || echo "::warning::$d missing: Resident Evil 2's cutscenes still end the game in this IPA"
done
# And the DxDiag provider of env.MADEIRA_OPTIN_DLLS = dxdiagn,ddraw (Far Cry 4): never ship one without the DirectShow
# patch (an unpatched one fails IDxDiagProvider::Initialize without devenum.dll, which a program treats as no provider).
if [ -f app/Madeira/arm64ec-windows/dxdiagn-optin.dll ]; then
  python3 tools/patch-wine-dxdiagn-directshow.py --verify app/Madeira/arm64ec-windows/dxdiagn-optin.dll
else
  echo "::warning::dxdiagn-optin.dll missing: env.MADEIRA_OPTIN_DLLS = dxdiagn does nothing in this IPA"
fi
# And the combase-optin.dll of env.MADEIRA_OPTIN_DLLS = combase (Unreal Engine 5's loading thread): never ship one without the
# implicit MTA, of another machine type, or with other exports than the shipped combase.dll.
if [ -f app/Madeira/arm64ec-windows/combase-optin.dll ]; then
  python3 tools/patch-wine-combase-implicit-mta.py --verify app/Madeira/arm64ec-windows/combase-optin.dll \
    app/Madeira/arm64ec-windows/combase.dll
else
  echo "::warning::combase-optin.dll missing: env.MADEIRA_OPTIN_DLLS = combase does nothing in this IPA"
fi
# And its ntdll-sync.dll, which the unix loader maps by default: never
# ship one whose SRW and critical-section exports are not the x64 bodies
# or whose exports are not the shipped ntdll.dll's plus madeira_sync_x64_off.
if [ -f app/Madeira/arm64ec-windows/ntdll-sync.dll ]; then
  python3 tools/patch-wine-ntdll-sync.py --verify app/Madeira/arm64ec-windows/ntdll-sync.dll \
    app/Madeira/arm64ec-windows/ntdll.dll
else
  echo "::warning::ntdll-sync.dll missing: every game maps the shipped ntdll.dll"
fi
# And ntdll-xsec.dll (thebcd69/bcd-games#4), mapped only by a game with env.MADEIRA_NTDLL_XSEC = 1
# (Diablo II: Resurrected): an ARM64EC image with the marker, the three log strings and the shipped ntdll.dll's exports.
if [ -f app/Madeira/arm64ec-windows/ntdll-xsec.dll ]; then
  python3 tools/patch-wine-ntdll-xsec.py --verify app/Madeira/arm64ec-windows/ntdll-xsec.dll \
    app/Madeira/arm64ec-windows/ntdll.dll
else
  echo "::warning::ntdll-xsec.dll missing: Diablo II: Resurrected's env.MADEIRA_NTDLL_XSEC = 1 maps the shipped ntdll.dll"
fi
