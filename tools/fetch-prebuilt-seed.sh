#!/bin/bash
# Put the prebuilt seed (build/prebuilt-seed.txt) into app/Madeira: empty
# app/Madeira/{arm64ec,aarch64,i386}-windows and app/Madeira/nls, then unpack the
# seed there. The archive is cached in ~/.cache/bcd-prebuilt and checked against its SHA-256.
set -euo pipefail
cd "$(dirname "$0")/.."
url=$(sed -n 's/^url=//p' build/prebuilt-seed.txt)
sha=$(sed -n 's/^sha256=//p' build/prebuilt-seed.txt)
cache="${BCD_PREBUILT_CACHE:-$HOME/.cache/bcd-prebuilt}"
file="$cache/$sha-$(basename "$url")"
mkdir -p "$cache"
if [ ! -f "$file" ] || [ "$(shasum -a 256 "$file" | cut -d' ' -f1)" != "$sha" ]; then
    curl -fL --retry 3 -o "$file.part" "$url"
    have=$(shasum -a 256 "$file.part" | cut -d' ' -f1)
    if [ "$have" != "$sha" ]; then
        echo "::error::prebuilt seed hash mismatch (expected $sha, found $have)" >&2
        rm -f "$file.part"
        exit 1
    fi
    mv "$file.part" "$file"
fi
for d in arm64ec-windows aarch64-windows i386-windows nls; do
    rm -rf "app/Madeira/$d"
done
tar -xJf "$file"
echo "prebuilt seed: $(basename "$url") ($sha)"
