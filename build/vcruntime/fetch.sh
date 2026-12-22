#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The VC++ runtime DLLs from Microsoft's VC_redist.x64.exe into app/Madeira/x86_64-vcruntime (tools/fetch-vcruntime.md).
GITHUB_WORKSPACE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
set +e
shopt -s nullglob
DEST="$GITHUB_WORKSPACE/app/Madeira/x86_64-vcruntime"
WANT="concrt140.dll msvcp140.dll msvcp140_1.dll msvcp140_2.dll
      msvcp140_atomic_wait.dll msvcp140_codecvt_ids.dll vcamp140.dll
      vccorlib140.dll vcomp140.dll vcruntime140.dll vcruntime140_1.dll
      vcruntime140_threads.dll mfc140.dll mfc140u.dll"
NWANT=$(echo $WANT | wc -w | tr -d ' ')
command -v cabextract >/dev/null 2>&1 || brew install cabextract
command -v msiextract >/dev/null 2>&1 || brew install msitools

# tools/fetch-cached.sh: the plain curl call here; on the owner's Mac (BCD_DOWNLOAD_CACHE) only when Microsoft's copy changed
bash tools/fetch-cached.sh /tmp/vcr.exe https://aka.ms/vs/17/release/vc_redist.x64.exe \
  -fL --retry 3 --retry-delay 2
if [ ! -s /tmp/vcr.exe ]; then
  echo "::warning::VC_redist.x64.exe download failed -- MSVC games will not start"
  exit 0
fi
echo "downloaded $(wc -c < /tmp/vcr.exe | tr -d ' ') bytes"

rm -rf /tmp/vcx; mkdir -p /tmp/vcx/a /tmp/vcx/carve
cabextract -q -d /tmp/vcx/a /tmp/vcr.exe 2>&1 | tail -3

# Only if the scan came up empty: carve every cabinet out by its
# MSCF header and its own declared length.
if [ "$(find /tmp/vcx/a -type f | wc -l | tr -d ' ')" -lt 2 ]; then
  python3 - <<'PYEOF'
import struct
d = open('/tmp/vcr.exe', 'rb').read()
n = off = 0
while True:
    i = d.find(b'MSCF', off)
    if i < 0:
        break
    cb = struct.unpack_from('<I', d, i + 8)[0] if i + 36 <= len(d) else 0
    if 1000 < cb <= len(d) - i:
        open('/tmp/vcx/carve/c%d.cab' % n, 'wb').write(d[i:i + cb])
        n += 1
        off = i + cb
    else:
        off = i + 4
print('carved %d cabinet(s) by MSCF header' % n)
PYEOF
fi

# The payloads are named <name>.dll_amd64 and <name>.dll_arm64 --
# not <name>.dll, and not the F_CENTRAL_<name>_x64 an MSI cab would
# use. Rather than chase the spelling, read each candidate's PE
# header and take the one whose machine field is AMD64 (0x8664).
# Picking up the arm64 build by mistake would fail silently: FEX
# emulates x86-64, so an ARM64 DLL is the wrong binary in a file
# with the right name.
is_x64() {
  python3 -c "
import struct, sys
d = open(sys.argv[1], 'rb').read()
pe = struct.unpack_from('<I', d, 0x3c)[0] if len(d) > 0x40 else 0
ok = d[pe:pe+4] == b'PE\\0\\0' and struct.unpack_from('<H', d, pe+4)[0] == 0x8664
sys.exit(0 if ok else 1)" "$1" 2>/dev/null
}

collect() {
  FOUND=0; MISSING=""
  for d in $WANT; do
    base="${d%.dll}"
    src=""
    while IFS= read -r cand; do
      if is_x64 "$cand"; then src="$cand"; break; fi
    done < <(find /tmp/vcx -type f \
               \( -iname "$base.dll*" -o -iname "F_CENTRAL_${base}_*" \) \
               -print 2>/dev/null)
    if [ -n "$src" ]; then
      cp "$src" "$DEST/$d" && FOUND=$((FOUND+1))
    else
      MISSING="$MISSING $d"
    fi
  done
}

# Peel containers until all of them turn up, or nothing new appears.
for pass in 1 2 3 4; do
  BEFORE=$(find /tmp/vcx -type f 2>/dev/null | wc -l | tr -d ' ')
  find /tmp/vcx -type f -size +20k 2>/dev/null | while IFS= read -r f; do
    case "${f##*/}" in *.dll|*.DLL|*.exe|*.EXE|*_amd64|*_arm64|*_x86) continue ;; esac
    [ -d "$f.d" ] && continue
    mkdir -p "$f.d"
    cabextract -q -d "$f.d" "$f" > /dev/null 2>&1 \
      || msiextract -C "$f.d" "$f" > /dev/null 2>&1 \
      || rmdir "$f.d" 2>/dev/null
  done
  AFTER=$(find /tmp/vcx -type f 2>/dev/null | wc -l | tr -d ' ')
  collect
  echo "pass $pass: $BEFORE -> $AFTER files, $FOUND of $NWANT recovered"
  [ "$FOUND" -eq "$NWANT" ] && break
  [ "$BEFORE" = "$AFTER" ] && break
done

echo "::notice::vcruntime :: recovered $FOUND of $NWANT$([ -n "$MISSING" ] && echo " -- missing:$MISSING")"

if [ "$FOUND" -lt "$NWANT" ]; then
  echo "-- what the installer actually unpacked to (biggest 40) --"
  find /tmp/vcx -type f -size +20k -exec ls -S {} + 2>/dev/null \
    | head -40 | sed "s|/tmp/vcx/||"
fi

# tools/fetch-vcruntime.md: a truncated certificate table means the
# file is no longer an unmodified Microsoft binary.
python3 - "$DEST"/*.dll <<'PYEOF' || true
import struct, sys
for path in sys.argv[1:]:
    d = open(path, 'rb').read()
    pe = struct.unpack_from('<I', d, 0x3c)[0]
    off, size = struct.unpack_from('<II', d, pe + 24 + 112 + 4*8)
    ok = size and off + size <= len(d)
    print(('  signed  ' if ok else '  UNSIGNED'), path.split('/')[-1])
PYEOF
