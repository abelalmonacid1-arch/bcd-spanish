#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Direct3D 8 on DXMT's Direct3D 9 (crosire's d3d8to9) and DirectDraw through cnc-ddraw, both opt-in per game (round 602); no Wine runs.

Wine's d3d8.dll and ddraw.dll draw through wined3d, whose only 3D backend is OpenGL, and a phone has none. Two third-party DLLs, built
from their projects' own sources in third-party/, take their place for a 32-bit game whose file asks (env.MADEIRA_D3D8 = d3d9,
env.MADEIRA_DDRAW = cnc). The owner's rule is that nothing that works today changes, so:
  - the link helper (BCDGraphicsRoutes.c, compiled and run on temporary folders) links only for the one value of its variable, replaces the
    farm's link atomically, and leaves Wine's DLL in place when anything fails.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok &= bool(cond)


# --- the link helper -----------------------------------------------------------------------------------------------------
test_c = r'''
#include "BCDGraphicsRoutes.h"
#include <assert.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
static void touch(const char *dir, const char *name) { char p[1024]; snprintf(p, sizeof p, "%s/%s", dir, name); FILE *f = fopen(p, "w"); fputs(name, f); fclose(f); }
static void link_to(const char *dir, const char *name, const char *src) { char p[1024], s[1024]; snprintf(p, sizeof p, "%s/%s", dir, name); snprintf(s, sizeof s, "%s/%s", src, name); unlink(p); assert(symlink(s, p) == 0); }
static void target(const char *dir, const char *name, char *out) { char p[1024]; snprintf(p, sizeof p, "%s/%s", dir, name); ssize_t n = readlink(p, out, 1023); if (n < 0) { strcpy(out, "(none)"); return; } out[n] = 0; }
int main(int argc, char **argv) {
    const char *i386 = argv[1], *wow = argv[2];
    char line[512], t[1024], want[1024];
    touch(i386, "d3d8.dll"); touch(i386, "ddraw.dll"); touch(i386, "d3d8to9.dll");   /* no cnc-ddraw.dll in this bundle */
    link_to(wow, "d3d8.dll", i386); link_to(wow, "ddraw.dll", i386);
    assert(bcd_wow_route_count == 2);
    const BCDWowRoute *d8 = &bcd_wow_routes[0], *dd = &bcd_wow_routes[1];
    /* not asked: unset, empty, another value */
    assert(bcd_wow_route_apply(d8, NULL, wow, i386, line, sizeof line) == 0 && !line[0]);
    assert(bcd_wow_route_apply(d8, "", wow, i386, line, sizeof line) == 0);
    assert(bcd_wow_route_apply(d8, "wined3d", wow, i386, line, sizeof line) == 0);
    assert(bcd_wow_route_apply(d8, "D3D9", wow, i386, line, sizeof line) == 0);   /* exact value only */
    assert(bcd_wow_route_apply(dd, "d3d9", wow, i386, line, sizeof line) == 0);   /* another route's value */
    snprintf(want, sizeof want, "%s/d3d8.dll", i386); target(wow, "d3d8.dll", t); assert(!strcmp(t, want));   /* Wine's link untouched */
    /* asked: relinked, the line says so, no temporary file is left */
    assert(bcd_wow_route_apply(d8, "d3d9", wow, i386, line, sizeof line) == 1);
    assert(strstr(line, "[WineProc] MADEIRA_D3D8=d3d9: d3d8.dll -> d3d8to9.dll (") == line && strstr(line, "syswow64") && line[strlen(line) - 1] == '\n');
    snprintf(want, sizeof want, "%s/d3d8to9.dll", i386); target(wow, "d3d8.dll", t); assert(!strcmp(t, want));
    char tmpn[1100]; snprintf(tmpn, sizeof tmpn, "%s/d3d8.dll.bcd-new", wow); assert(access(tmpn, F_OK) != 0);
    /* applying it again is the same (a session start twice) */
    assert(bcd_wow_route_apply(d8, "d3d9", wow, i386, line, sizeof line) == 1);
    /* the DLL is not in this bundle: Wine's stays, the line says so */
    assert(bcd_wow_route_apply(dd, "cnc", wow, i386, line, sizeof line) == -1);
    assert(strstr(line, "[WineProc] MADEIRA_DDRAW=cnc but this build has no cnc-ddraw.dll -- Wine's ddraw.dll stays\n") == line);
    snprintf(want, sizeof want, "%s/ddraw.dll", i386); target(wow, "ddraw.dll", t); assert(!strcmp(t, want));
    /* the link cannot be made (no such folder): -1, nothing is created */
    assert(bcd_wow_route_apply(d8, "d3d9", "/nonexistent-bcd-folder", i386, line, sizeof line) == -1 && strstr(line, "stays"));
    /* the whole table from the environment: only d3d8 is set */
    link_to(wow, "d3d8.dll", i386);
    setenv("MADEIRA_D3D8", "d3d9", 1); unsetenv("MADEIRA_DDRAW");
    int fds[2]; assert(pipe(fds) == 0);
    assert(bcd_wow_routes_apply(wow, i386, fds[1]) == 1);
    close(fds[1]); char buf[2048]; ssize_t n = read(fds[0], buf, sizeof buf - 1); buf[n > 0 ? n : 0] = 0;
    assert(strstr(buf, "MADEIRA_D3D8=d3d9: d3d8.dll -> d3d8to9.dll") && !strstr(buf, "DDRAW"));
    unsetenv("MADEIRA_D3D8");
    link_to(wow, "d3d8.dll", i386);
    assert(pipe(fds) == 0);
    assert(bcd_wow_routes_apply(wow, i386, fds[1]) == 0);
    close(fds[1]); n = read(fds[0], buf, sizeof buf - 1); assert(n == 0);
    target(wow, "d3d8.dll", t); snprintf(want, sizeof want, "%s/d3d8.dll", i386); assert(!strcmp(t, want));
    puts("routes ok");
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / "t.c").write_text(test_c)
    (tmp / "i386").mkdir()
    (tmp / "wow").mkdir()
    cc = subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-I", str(root / "app/Madeira"), "-o", str(tmp / "t"), str(tmp / "t.c"), str(root / "app/Madeira/BCDGraphicsRoutes.c")],
                        capture_output=True, text=True)
    check("BCDGraphicsRoutes.c compiles without warnings", cc.returncode == 0)
    if cc.returncode:
        print(cc.stderr[-2000:])
    else:
        run = subprocess.run([str(tmp / "t"), str(tmp / "i386"), str(tmp / "wow")], capture_output=True, text=True)
        check("the link helper: only the exact value links, atomically (no .bcd-new left), a missing DLL or a failed link leaves Wine's link, the table reads the environment",
              run.returncode == 0 and "routes ok" in run.stdout)
        if run.returncode:
            print(run.stdout, run.stderr)

print("PASS: Direct3D 8 on Direct3D 9 and DirectDraw through cnc-ddraw, opt-in" if ok else "FAILED")
sys.exit(0 if ok else 1)
