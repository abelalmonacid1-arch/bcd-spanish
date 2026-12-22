#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Wine's ntdll unix side for iOS (app/Madeira/libntdll_unix.a), with the crypto call tables.
# inputs: sub:wine build/ntdll-unix build/madeira_cfg.h build/gnutls-ios cmd:xcodebuild%20-version
# inputs: cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/libntdll_unix.a
set -o pipefail
bash build/ntdll-unix/build.sh
nm -gU app/Madeira/libntdll_unix.a 2>/dev/null | awk '{print $NF}' | sort -u > build/obj/ntdll-defined-syms.txt
MISSING=""
for s in bcrypt_unix_call_funcs secur32_unix_call_funcs crypt32_unix_call_funcs \
         ws2_32_unix_call_funcs dwrite_unix_call_funcs winedmo_unix_call_funcs \
         opengl32_unix_call_funcs opengl32_unix_call_wow64_funcs winevulkan_unix_call_funcs winevulkan_unix_call_wow64_funcs; do
    grep -qx "_$s" build/obj/ntdll-defined-syms.txt || MISSING="$MISSING $s"
done
[ -z "$MISSING" ] || { echo "::error::libntdll_unix.a defines none of ::$MISSING"; exit 1; }
