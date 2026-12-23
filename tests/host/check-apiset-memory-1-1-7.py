#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Check ApiSetQueryApiSetPresenceEx's contract matching with api-ms-win-core-memory-l1-1-7.

wine/dlls/ntdll/loader.c matches an equal or older contract revision (apiset_name_matches, compiled and run here).
"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
wine = Path(os.environ.get("WINE_SRC") or (root / "wine" if (root / "wine/dlls/ntdll/loader.c").is_file() else Path.home() / "madeira-bcd/wine"))
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if (detail and not cond) else ""))
    ok = ok and bool(cond)


with tempfile.TemporaryDirectory(prefix="bcd-apiset-") as tmp:
    t = Path(tmp)
    loader_out = (wine / "dlls/ntdll/loader.c").read_text()

    # Extract and test apiset_name_matches on host.
    h_start = loader_out.index("/* madeira-bcd (OpenSmash, memory-l1-1-7):")
    h_end = loader_out.index("NTSTATUS WINAPI ApiSetQueryApiSetPresenceEx(", h_start)
    helper = loader_out[h_start:h_end]
    c_file = t / "apiset_test.c"
    c_file.write_text(r'''
#include <assert.h>
#include <ctype.h>
#include <stdint.h>
#include <stdio.h>
#include <wchar.h>
typedef uint16_t WCHAR;
typedef uint32_t ULONG;
typedef int BOOL;
#define TRUE 1
#define FALSE 0
static int wcsnicmp(const WCHAR *a, const WCHAR *b, ULONG n) {
    for (ULONG i = 0; i < n; i++) {
        int ca = tolower((unsigned char)a[i]), cb = tolower((unsigned char)b[i]);
        if (ca != cb) return ca - cb;
    }
    return 0;
}
''' + helper + r'''
static void make_w(WCHAR *dst, const char *s, ULONG *len) {
    ULONG n = 0;
    while (s[n]) { dst[n] = (unsigned char)s[n]; n++; }
    *len = n;
}
int main(void) {
    WCHAR sch[64], req[64];
    ULONG slen, rlen;
    make_w(sch, "api-ms-win-core-memory-l1-1-7", &slen);
    ULONG sbytes = slen * sizeof(WCHAR);

    make_w(req, "api-ms-win-core-memory-l1-1-7", &rlen);
    assert(apiset_name_matches(sch, sbytes, req, rlen) == TRUE);
    make_w(req, "api-ms-win-core-memory-l1-1-4", &rlen);
    assert(apiset_name_matches(sch, sbytes, req, rlen) == TRUE);
    make_w(req, "api-ms-win-core-memory-l1-1-0", &rlen);
    assert(apiset_name_matches(sch, sbytes, req, rlen) == TRUE);
    make_w(req, "api-ms-win-core-memory-l1-1-8", &rlen);
    assert(apiset_name_matches(sch, sbytes, req, rlen) == FALSE);
    make_w(req, "api-ms-win-core-memory-l2-1-0", &rlen);
    assert(apiset_name_matches(sch, sbytes, req, rlen) == FALSE);
    make_w(req, "api-ms-win-core-memory-l1-1-foo", &rlen);
    assert(apiset_name_matches(sch, sbytes, req, rlen) == FALSE);
    puts("PASS: apiset_name_matches contract revisions");
    return 0;
}
''')
    exe = t / "apiset_test"
    cc = subprocess.run(["cc", "-O2", "-Wall", "-Wextra", str(c_file), "-o", str(exe)], capture_output=True, text=True)
    check("apiset_name_matches host test compiles", cc.returncode == 0, cc.stderr)
    if cc.returncode == 0:
        res = subprocess.run([str(exe)], capture_output=True, text=True)
        print(res.stdout, end="")
        check("apiset_name_matches host test passes", res.returncode == 0, res.stderr)

print("PASS: apiset memory-l1-1-7" if ok else "FAILED: apiset memory-l1-1-7")
sys.exit(0 if ok else 1)
