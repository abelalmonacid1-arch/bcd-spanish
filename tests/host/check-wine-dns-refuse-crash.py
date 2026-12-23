#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""ws2_32 can refuse Valve's crash-upload host at once (night round 2026-11-11, T2 S-GM1; on by default from build 674).

Garry's Mod (GYG6SG) and RDR2 (2PGRBB) in BCD Dock waited 150 s for crash.steampowered.com:443 on a network that drops it.
"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True

FILE = "dlls/ws2_32/unixlib.c"


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wine = None
for cand in (root / "wine", Path(os.environ.get("WINE_SRC", "/nonexistent")), Path.home() / "madeira-bcd/wine"):
    if (cand / FILE).is_file():
        wine = cand
        break
if not wine:
    print("SKIP: no wine source (check out the submodule or set WINE_SRC)")
    print("PASS: the DNS wrapper can refuse the crash host (static part)" if ok else "FAIL: dns refuse crash")
    sys.exit(0 if ok else 1)
patched = (wine / FILE).read_text()
with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    start = patched.rindex("#ifdef WINE_IOS\n", 0, patched.index("extern void *objc_autoreleasePoolPush(void);")) + len("#ifdef WINE_IOS\n")
    helper = patched[start:patched.index("#endif", start)]
    helper = re.sub(r"#include <[a-z/]+\.h>\n", "", helper)

    def build(helper_text, name):
        code = r'''
#define _GNU_SOURCE
#include <errno.h>
#include <netdb.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <time.h>
#include <unistd.h>
static int fake_calls;
static int fake_gai( const char *node, const char *service, const struct addrinfo *hints, struct addrinfo **res )
{
    fake_calls++;
    *res = calloc( 1, sizeof(struct addrinfo) );
    (*res)->ai_family = AF_INET;
    return 0;
}
#define getaddrinfo fake_gai
void *objc_autoreleasePoolPush(void) { return (void *)1; }
void objc_autoreleasePoolPop(void *p) { (void)p; }
@HELPER@
int main( int argc, char **argv )
{
    int i;
    for (i = 1; i < argc; i++)
    {
        struct addrinfo *res = (struct addrinfo *)0x1;
        int before = fake_calls, ret = madeira_dns_getaddrinfo( strcmp( argv[i], "NULL" ) ? argv[i] : NULL, "443", NULL, &res );
        printf( "%s ret=%d lookups=%d res=%s\n", argv[i], ret, fake_calls - before, res ? "set" : "null" );
    }
    return 0;
}
'''.replace("@HELPER@", helper_text)
        (t / (name + ".c")).write_text(code)
        r = subprocess.run([shutil.which("cc"), "-std=gnu11", "-Wall", "-Wno-unused-function", "-o", str(t / name), str(t / (name + ".c"))],
                           capture_output=True, text=True)
        return t / name if r.returncode == 0 else r.stderr

    exe = build(helper, "h")
    check("the wrapper compiles on the host", isinstance(exe, Path), exe)
    if isinstance(exe, Path):
        def run(names, key=None, e=None):
            env = dict(os.environ)
            env.pop("MADEIRA_DNS_REFUSE_CRASH", None)
            env.pop("MADEIRA_DNS_TIMEOUT_MS", None)
            if key is not None:
                env["MADEIRA_DNS_REFUSE_CRASH"] = key
            env.update(e or {})
            p = subprocess.run([str(exe)] + names, capture_output=True, text=True, env=env)
            return p.returncode, p.stdout.splitlines(), p.stderr.splitlines()
        names = ["crash.steampowered.com", "CRASH.SteamPowered.COM", "crash.steampowered.com.example", "steampowered.com", "api.steampowered.com", "NULL"]
        rc, out, err = run(names, "0")
        check("key 0: every name, the crash host included, reaches the lookup; no refusal line (the old behaviour, still one line away)",
              rc == 0 and all(" lookups=1 " in l or l.startswith("NULL") for l in out) and not [l for l in err if "refused" in l], (out, err))
        rc, out, err = run(names)
        check("key unset (default on from build 674): the exact name, in any case, is refused at once; the other names reach the lookup",
              rc == 0 and [l.split(" lookups=")[1][0] for l in out] == ["0", "0", "1", "1", "1", "1"]
              and len([l for l in err if "refused #" in l]) == 2, (out, err))
        rc, out, err = run(names, "1")
        refused = [l for l in out if l.startswith(("crash.steampowered.com ", "CRASH.SteamPowered.COM "))]
        check("key 1: the exact name, in any case, is refused with EAI_NONAME and the lookup is never made",
              rc == 0 and len(refused) == 2 and all(re.fullmatch(r"\S+ ret=%d lookups=0 res=null" % 8 if sys.platform == "darwin" else r"\S+ ret=-2 lookups=0 res=null", l)
                                                    for l in refused), (out, err))
        check("key 1: two `refused` lines, one per call, with the name", len([l for l in err if "refused #" in l and "EAI_NONAME at once (MADEIRA_DNS_REFUSE_CRASH)" in l]) == 2, err)
        others = [l for l in out if not l.startswith(("crash.steampowered.com ", "CRASH.SteamPowered.COM "))]
        check("key 1: another name, a longer name that starts with it, steampowered.com and a NULL node are untouched",
              len(others) == 4 and all("ret=0 lookups=1 res=set" in l for l in others if not l.startswith("NULL")) and others[-1].startswith("NULL ret=0 lookups=1"), others)
        rc, out, err = run(["crash.steampowered.com"], "1", {"MADEIRA_DNS_TIMEOUT_MS": "300"})
        check("key 1 with the bounded lookup on: still refused at once, no thread", rc == 0 and out and "lookups=0" in out[0], (out, err))

print("PASS: the DNS wrapper can refuse the crash host" if ok else "FAIL: dns refuse crash")
sys.exit(0 if ok else 1)
