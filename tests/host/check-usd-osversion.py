#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_USD_OSVERSION: the shared data page's Windows version block as upstream Wine's wineboot writes it (round 630, agent U S10).

SHINOBI: Art of Vengeance (5XMBFM), Football Manager 27 (88YTP3), Football Manager 2024 (DQY7RZ), RAIDOU Remastered, FINAL FANTASY
RESONANCE DEMO and Persona 3 Reload read KUSER_SHARED_DATA's version block (+0x260 NtBuildNumber ... +0x273) thousands of times
([subfloor] ml956) before they stop inside their own protection code. Upstream Wine fills that block in wineboot.exe
(programs/wineboot/wineboot.c, create_user_shared_data); BCD never starts wineboot.exe (env_ios.c's run_wineboot calls
virtual_init_user_shared_data instead), so the block reads 0.0.0 while the PEB says 10.0.19045. The key, off by default, writes
wineboot's values for that Windows 10.
"""
from pathlib import Path
import re, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
virt = (root / "build/ntdll-unix/virtual_ios.c").read_text()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1800]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


fn = virt[virt.index("void virtual_init_user_shared_data(void)\n{\n"):]
fn = fn[:fn.index("\n}\n") + 3]
start = fn.index("#ifdef WINE_IOS\n    /* madeira-bcd (round 630, agent U S10;")
block = fn[start:fn.index("#endif\n", start) + len("#endif\n")]

body = block[block.index("    {\n        const char *usd_ver"):block.rindex("    }\n") + 6]
harness = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
typedef uint16_t WCHAR;
typedef uint32_t ULONG;
typedef unsigned char BOOLEAN;
#define TRUE 1
#define VER_SUITE_SINGLEUSERTS 0x00000100
typedef enum { NtProductWinNt = 1, NtProductLanManNt, NtProductServer } NT_PRODUCT_TYPE;
typedef struct {
    unsigned char pad0[0x30];
    WCHAR NtSystemRoot[260];
    unsigned char pad1[0x260 - 0x30 - 520];
    ULONG NtBuildNumber;
    NT_PRODUCT_TYPE NtProductType;
    BOOLEAN ProductTypeIsValid;
    unsigned char pad2[3];
    ULONG NtMajorVersion;
    ULONG NtMinorVersion;
    unsigned char pad3[0x2d0 - 0x274];
    ULONG SuiteMask;
    unsigned char pad4[0x1000 - 0x2d4];
} KUSER_SHARED_DATA;
_Static_assert(offsetof(KUSER_SHARED_DATA, NtSystemRoot) == 0x30, "root");
_Static_assert(offsetof(KUSER_SHARED_DATA, NtBuildNumber) == 0x260, "build");
_Static_assert(offsetof(KUSER_SHARED_DATA, NtProductType) == 0x264, "product");
_Static_assert(offsetof(KUSER_SHARED_DATA, ProductTypeIsValid) == 0x268, "valid");
_Static_assert(offsetof(KUSER_SHARED_DATA, NtMajorVersion) == 0x26c, "major");
_Static_assert(offsetof(KUSER_SHARED_DATA, NtMinorVersion) == 0x270, "minor");
_Static_assert(offsetof(KUSER_SHARED_DATA, SuiteMask) == 0x2d0, "suite");
static void init(KUSER_SHARED_DATA *data)
{
''' + body + r'''
}
int main(int argc, char **argv)
{
    static KUSER_SHARED_DATA page, before;
    for (size_t i = 0; i < sizeof(page); i++) ((unsigned char *)&page)[i] = (unsigned char)(i * 7 + 3);
    memcpy(&before, &page, sizeof(page));
    if (argc > 1) setenv("MADEIRA_USD_OSVERSION", argv[1], 1); else unsetenv("MADEIRA_USD_OSVERSION");
    init(&page);
    size_t changed = 0, outside = 0;
    for (size_t i = 0; i < sizeof(page); i++) {
        if (((unsigned char *)&page)[i] == ((unsigned char *)&before)[i]) continue;
        changed++;
        int in = (i >= 0x30 && i < 0x30 + 22) || (i >= 0x260 && i < 0x269) || (i >= 0x26c && i < 0x274) || (i >= 0x2d0 && i < 0x2d4);
        if (!in) outside++;
    }
    char root[16] = {0};
    for (int i = 0; i < 15 && page.NtSystemRoot[i]; i++)
        root[i] = page.NtSystemRoot[i] >= 0x20 && page.NtSystemRoot[i] < 0x7f ? (char)page.NtSystemRoot[i] : '?';
    printf("changed=%zu outside=%zu build=%u product=%u valid=%u major=%u minor=%u suite=0x%x root=%s term=%u\n", changed, outside,
           page.NtBuildNumber, (unsigned)page.NtProductType, page.ProductTypeIsValid, page.NtMajorVersion, page.NtMinorVersion,
           page.SuiteMask, root, (unsigned)page.NtSystemRoot[10]);
    return 0;
}
'''
cc = shutil.which("cc") or shutil.which("clang")
if not cc:
    print("skip the compiled part: no C compiler")
else:
    with tempfile.TemporaryDirectory(prefix="madeira-usd-ver-") as d:
        d = Path(d)
        (d / "t.c").write_text(harness)
        b = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", str(d / "t.c"), "-o", str(d / "t")], capture_output=True, text=True)
        check("the block builds on the host over a page at wdm.h's offsets (warnings are errors)", b.returncode == 0, b.stderr[-1500:])
        if b.returncode == 0:
            for v in (None, "", "0", "11", " 1", "1 ", "true"):
                r = subprocess.run([str(d / "t")] + ([] if v is None else [v]), capture_output=True, text=True)
                check("key %r: no byte of the page changes, nothing is printed" % (v,),
                      r.stdout.startswith("changed=0 outside=0 ") and r.stderr == "", r.stdout + r.stderr)
            r = subprocess.run([str(d / "t"), "1"], capture_output=True, text=True)
            out = r.stdout.strip()
            check("key 1: the seven fields hold wineboot's Windows 10 values, nothing else changes",
                  re.match(r"changed=\d+ outside=0 build=19045 product=1 valid=1 major=10 minor=0 suite=0x100 root=C:\\windows term=0$", out)
                  is not None, out)
            check("key 1: one [usd-ver] line says so", r.stderr.count("[usd-ver] r630 MADEIRA_USD_OSVERSION=1") == 1
                  and "build=19045 major=10 minor=0 product=1 suite=0x100" in r.stderr, r.stderr)

print("PASS: the shared page's Windows version block (MADEIRA_USD_OSVERSION)" if ok else "FAILED: MADEIRA_USD_OSVERSION")
sys.exit(0 if ok else 1)
