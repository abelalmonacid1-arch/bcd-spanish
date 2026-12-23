#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Dock: the Steam client entries step creates a key that is missing instead of ending the start with host result 42
(madeira-dock/src/launch.c; night round 2026-11-11; ZB8E97, RAC3KD, GNWWRT, GWX5H2, DP9TVR: launch-registry-step=2,
launch-registry-error=2 after the 1 s retry, every game of those prefixes).
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


dock = next((d for d in (root / "madeira-dock", Path.home() / "madeira-bcd/madeira-dock") if (d / "src/launch.c").is_file()), None)
if dock is None:
    print("skip: the Dock source is not at hand (madeira-dock submodule)")
else:
    once = (dock / "src/launch.c").read_text()
    with tempfile.TemporaryDirectory(prefix="madeira-dock-registry-create-") as td:
        t = Path(td)
        cut = once[once.index("    int registry_step = 0;\n"):]
        cut = cut[:cut.index("    o->event(\"launch-client-discovery-published\", 1);\n")]
        harness = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>
typedef void *HKEY; typedef long LSTATUS; typedef unsigned int DWORD; typedef unsigned int REGSAM;
#define ERROR_SUCCESS 0L
#define ERROR_FILE_NOT_FOUND 2L
#define ERROR_PATH_NOT_FOUND 3L
#define ERROR_ACCESS_DENIED 5L
#define KEY_QUERY_VALUE 1
#define KEY_SET_VALUE 2
#define REG_CREATED_NEW_KEY 1
#define REG_OPENED_EXISTING_KEY 2
#define KEY_WOW64_64KEY 0x100
#define KEY_WOW64_32KEY 0x200
static HKEY HKEY_CURRENT_USER = (HKEY)1, HKEY_LOCAL_MACHINE = (HKEY)2;
struct saved_value { HKEY key; const wchar_t *name; };
struct obs { void (*event)(const char *, int32_t); void (*sleep_ms)(uint32_t); };
static char log_[768];
static void ev(const char *n, int32_t v) { char b[96]; snprintf(b, sizeof b, "%s=%d ", n, v); strncat(log_, b, sizeof log_ - strlen(log_) - 1); }
static void sl(uint32_t ms) { char b[32]; snprintf(b, sizeof b, "sleep=%u ", ms); strncat(log_, b, sizeof log_ - strlen(log_) - 1); }
/* the registry: which keys exist, the error an open of a missing key answers, whether a create works, the probes' keys */
static int user_there, machine_there, create_fails, creates, probe_seen[5]; static LSTATUS missing_error; static const wchar_t *flag;
static LSTATUS RegOpenKeyExW(HKEY root, const wchar_t *path, DWORD o, REGSAM sam, HKEY *out)
{
    (void)o;
    *out = (HKEY)0xbad;
    if (root == HKEY_CURRENT_USER && !wcscmp(path, L"Software\\Valve\\Steam\\ActiveProcess")) {
    if (user_there) { *out = (HKEY)0x10; return ERROR_SUCCESS; }
    return missing_error;
    }
    if (root == HKEY_LOCAL_MACHINE && !wcscmp(path, L"Software\\Valve\\Steam") && (sam & KEY_WOW64_32KEY)) {
    if (machine_there) { *out = (HKEY)0x20; return ERROR_SUCCESS; }
    return missing_error;
    }
    /* the probes (no view flag or the 64-bit view) */
    if (root == HKEY_LOCAL_MACHINE && !wcscmp(path, L"Software\\Valve\\Steam") && !(sam & 0x300)) { if (probe_seen[0]) { *out = (HKEY)0x30; return ERROR_SUCCESS; } return ERROR_FILE_NOT_FOUND; }
    if (root == HKEY_LOCAL_MACHINE && !wcscmp(path, L"Software\\Wow6432Node\\Valve\\Steam") && (sam & KEY_WOW64_64KEY)) { if (probe_seen[1]) { *out = (HKEY)0x30; return ERROR_SUCCESS; } return ERROR_FILE_NOT_FOUND; }
    if (root == HKEY_LOCAL_MACHINE && !wcscmp(path, L"Software") && !(sam & 0x300)) { if (probe_seen[2]) { *out = (HKEY)0x30; return ERROR_SUCCESS; } return ERROR_FILE_NOT_FOUND; }
    if (root == HKEY_LOCAL_MACHINE && !wcscmp(path, L"Software\\Wow6432Node") && (sam & KEY_WOW64_64KEY)) { if (probe_seen[3]) { *out = (HKEY)0x30; return ERROR_SUCCESS; } return ERROR_FILE_NOT_FOUND; }
    if (root == HKEY_CURRENT_USER && !wcscmp(path, L"Software\\Valve\\Steam\\ActiveProcess")) { if (probe_seen[4]) { *out = (HKEY)0x30; return ERROR_SUCCESS; } return ERROR_FILE_NOT_FOUND; }
    return ERROR_FILE_NOT_FOUND;
}
static LSTATUS RegCreateKeyExW(HKEY root, const wchar_t *path, DWORD r, wchar_t *cls, DWORD opt, REGSAM sam, void *sa, HKEY *out, DWORD *disp)
{
    (void)r; (void)cls; (void)opt; (void)sa;
    ++creates;
    if (create_fails) { *out = (HKEY)0xbad; return ERROR_ACCESS_DENIED; }
    if (root == HKEY_CURRENT_USER && !wcscmp(path, L"Software\\Valve\\Steam\\ActiveProcess") && !(sam & KEY_WOW64_32KEY)) {
    *disp = user_there ? REG_OPENED_EXISTING_KEY : REG_CREATED_NEW_KEY; user_there = 1; *out = (HKEY)0x10; return ERROR_SUCCESS;
    }
    if (root == HKEY_LOCAL_MACHINE && !wcscmp(path, L"Software\\Valve\\Steam") && (sam & KEY_WOW64_32KEY)) {
    *disp = machine_there ? REG_OPENED_EXISTING_KEY : REG_CREATED_NEW_KEY; machine_there = 1; *out = (HKEY)0x20; return ERROR_SUCCESS;
    }
    *out = (HKEY)0xbad;
    return ERROR_FILE_NOT_FOUND;
}
static LSTATUS RegCloseKey(HKEY key) { (void)key; return ERROR_SUCCESS; }
static bool wide_flag(const wchar_t *name, wchar_t expected) { (void)name; return flag && wcslen(flag) == 1 && flag[0] == expected && !wcscmp(name, L"MADEIRA_DOCK_REGISTRY_CREATE"); }
static int published;
static bool publish(struct saved_value *v, DWORD value) { (void)v; (void)value; ++published; return true; }
static DWORD GetCurrentProcessId(void) { return 42; }
static int run(int has_user, int has_machine, LSTATUS miss, int cfails, const wchar_t *f, int p0, int p1, int p2, int p3, int p4)
{
    struct obs obs = { ev, sl }, *o = &obs;
    HKEY active = NULL, machine = NULL;
    struct saved_value values[3] = {{0}};
    uint64_t steamid = 7;
    user_there = has_user; machine_there = has_machine; missing_error = miss; create_fails = cfails; flag = f; creates = 0; published = 0; log_[0] = 0;
    probe_seen[0] = p0; probe_seen[1] = p1; probe_seen[2] = p2; probe_seen[3] = p3; probe_seen[4] = p4;
''' + cut + r'''
    (void)values; (void)active; (void)machine;
    printf("ok|%s|u%d m%d c%d p%d\n", log_, user_there, machine_there, creates, published);
    return 0;
done:
    printf("42|%s|u%d m%d c%d p%d\n", log_, user_there, machine_there, creates, published);
    return 42;
}
int main(void)
{
    run(1, 1, ERROR_FILE_NOT_FOUND, 0, NULL, 0, 0, 0, 0, 0);       /* both keys there */
    run(1, 0, ERROR_FILE_NOT_FOUND, 0, NULL, 0, 0, 0, 0, 0);       /* the machine key missing: created */
    run(0, 0, ERROR_FILE_NOT_FOUND, 0, NULL, 0, 0, 0, 0, 0);       /* both missing: both created */
    run(0, 1, ERROR_PATH_NOT_FOUND, 0, NULL, 0, 0, 0, 0, 0);       /* the ActiveProcess key missing, path error */
    run(1, 0, ERROR_FILE_NOT_FOUND, 1, NULL, 0, 1, 1, 1, 0);      /* a create that fails: the probe, the old events */
    run(1, 0, ERROR_FILE_NOT_FOUND, 0, L"0", 1, 0, 1, 0, 1);      /* MADEIRA_DOCK_REGISTRY_CREATE=0 */
    run(1, 0, ERROR_ACCESS_DENIED, 0, NULL, 0, 0, 0, 0, 0);        /* another error: no create */
    run(0, 0, ERROR_FILE_NOT_FOUND, 0, L"1", 0, 0, 0, 0, 0);       /* the flag set to 1 is not 0: created */
    return 0;
}
'''
        cc = shutil.which("cc") or shutil.which("clang")
        if cc:
            (t / "h.c").write_text(harness)
            b = subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-variable", "-Wno-unused-function",
                                "-Wno-unused-label", "-Wno-unused-parameter", str(t / "h.c"), "-o", str(t / "h")], capture_output=True, text=True)
            check("the step builds on the host (C11, warnings are errors)", b.returncode == 0, b.stderr[-1500:])
            if b.returncode == 0:
                out = subprocess.run([str(t / "h")], capture_output=True, text=True).stdout.splitlines()
                check("both keys there: nothing reported, nothing created, three values", out[0] == "ok||u1 m1 c0 p3", out)
                check("the machine key missing: one retry, then it is created and the values go out (step 2 never reported)",
                      out[1] == "ok|launch-registry-retry=2 sleep=1000 launch-registry-created=2 |u1 m1 c1 p3", out)
                check("both keys missing: the ActiveProcess key first, then the machine key, one retry in between",
                      out[2] == "ok|launch-registry-retry=1 sleep=1000 launch-registry-created=1 launch-registry-created=2 |u1 m1 c2 p3", out)
                check("a missing ActiveProcess key (path error) is created too; the machine key that exists is opened by its create and not reported",
                      out[3] == "ok|launch-registry-retry=1 sleep=1000 launch-registry-created=1 |u1 m1 c2 p3", out)
                check("a create that fails: its error, the probe (bits 1, 2, 3 seen, and 4: the ActiveProcess key opened = 30), the old step and error; the start ends in 42",
                      out[4] == "42|launch-registry-retry=2 sleep=1000 launch-registry-create-error=5 launch-registry-probe=30 "
                                "launch-registry-step=2 launch-registry-error=2 |u1 m0 c1 p0", out)
                check("MADEIRA_DOCK_REGISTRY_CREATE=0: nothing created, the probe (bits 0, 2, 4 = 21) and the old events",
                      out[5] == "42|launch-registry-retry=2 sleep=1000 launch-registry-probe=21 launch-registry-step=2 launch-registry-error=2 |u1 m0 c0 p0", out)
                check("an error other than not found is not repaired: no create (the probe sees only the ActiveProcess key: 16)",
                      out[6] == "42|launch-registry-retry=2 sleep=1000 launch-registry-probe=16 launch-registry-step=2 launch-registry-error=5 |u1 m0 c0 p0", out)
                check("the flag at 1 is not off: created", out[7].startswith("ok|launch-registry-retry=1 sleep=1000 launch-registry-created=1 launch-registry-created=2 "), out)
        else:
            print("skip the host build: no C compiler")

print("PASS: Dock registry create" if ok else "FAILED: Dock registry create")
sys.exit(0 if ok else 1)
