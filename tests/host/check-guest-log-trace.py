#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The [guest-log] mirror in Wine's ntdll also mirrors the managed stack trace under an exception line; no Wine runs.

Blasphemous (JPZBGJ, build 622): "Ups! There was an unhandled exception: NullReferenceException" reached the session log, the
frames under it ("  at Foo.Bar () ...") did not (no keyword), so nothing named the call that failed.

1. Reads the committed dlls/ntdll/unix/file.c of the wine checkout ($WINE_SRC or ./wine): the trace call comes before the
   keyword filter and jumps to its keep_line label.
2. Compiles that file's mirror region (guest-log-test:begin .. end) and writes real files: after an exception line the frames
   ("  at ...", "(Filename: ...") are kept, 12 after each and 36 a process, inside the line budget; a frame with no exception line
   before it, or after a line of another kind, is not; MADEIRA_GUEST_LOG=all and =0 are as before.
"""
from pathlib import Path
import os, re, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
wine = Path(os.environ.get("WINE_SRC", root / "wine"))
real = wine / "dlls/ntdll/unix/file.c"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if (detail and not cond) else ""))
    ok = ok and bool(cond)


with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    patched = real.read_text()
    check("wine file.c: carries the trace call before the keyword filter and its label",
          "static int ios_guest_log_trace(" in patched
          and patched.count("goto keep_line;") == 1 and patched.count("\nkeep_line:\n") == 1
          and patched.index("goto keep_line;") < patched.index("ios_guest_log_keep( (const char *)text + start, len )) continue;\nkeep_line:"))

    region = patched[patched.index("/* guest-log-test:begin"):patched.index("/* guest-log-test:end */")]
    harness = r"""
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>
typedef unsigned short WCHAR;
typedef struct { unsigned short Length, MaximumLength; WCHAR *Buffer; } UNICODE_STRING;
typedef struct { UNICODE_STRING ImagePathName; } RTL_USER_PROCESS_PARAMETERS;
typedef struct { RTL_USER_PROCESS_PARAMETERS *ProcessParameters; } PEB;
typedef struct { PEB *Peb; } TEB;
static RTL_USER_PROCESS_PARAMETERS pp_;
static PEB peb_ = { &pp_ };
static TEB teb_ = { &peb_ };
#define NtCurrentTeb() (&teb_)
static unsigned int GetCurrentThreadId(void) { return 0x24; }
""" + region + r"""
static int open_file( const char *dir, const char *name )
{
    char p[512]; snprintf( p, sizeof(p), "%s/%s", dir, name );
    return open( p, O_CREAT | O_TRUNC | O_WRONLY, 0644 );
}
static void put( int fd, const char *s ) { ios_guest_log_mirror( fd, s, (unsigned)strlen( s ) ); }
int main( int argc, char **argv )
{
    const char *dir = argv[1];
    int o = open_file( dir, "output_log.txt" ), s = open_file( dir, "settings.txt" ), i;
    put( o, "  at Lone.Frame () [0x00000] in <filename unknown>:0\n" );           /* no exception line before it */
    put( o, "Ups! There was an unhandled exception: NullReferenceException\n" );
    put( o, "NullReferenceException: Object reference not set to an instance of an object\n" );
    put( o, "  at A.B () [0x00000] in <filename unknown>:0\n" );
    put( o, "   at C.D()\n" );                                                       /* .NET's three blanks */
    put( o, "(Filename: <filename unknown> Line: 0)\n" );
    put( o, "a plain line ends the trace\n" );
    put( o, "  at E.F () [0x00000] in <filename unknown>:0\n" );                  /* after the trace ended */
    put( s, "NullReferenceException: in a settings file\n  at S.T ()\n" );           /* not a log file: nothing */
    for (i = 0; i < 20; i++)                                                      /* 36 frame lines a process at most */
    {
        char l[160];
        snprintf( l, sizeof(l), "E%dException: boom\n  at X%d.Y () [0x00000] in <filename unknown>:0\n"
                                "  at Z%d.W () [0x00000] in <filename unknown>:0\n", i, i, i );
        put( o, l );
    }
    return 0;
}
"""
    c = t / "gl.c"; c.write_text(harness)
    exe = t / "gl"
    cc = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wno-unused-function", "-fsanitize=address,undefined", str(c), "-o", str(exe)],
                        capture_output=True, text=True)
    check("the mirror compiles on the host (-Wall)", cc.returncode == 0 and "warning" not in cc.stderr, cc.stderr[-2000:])

    def run_exe(env_extra):
        d = tempfile.mkdtemp(dir=t)
        env = {k: v for k, v in os.environ.items() if not k.startswith("MADEIRA_GUEST_LOG")}
        env.update(env_extra)
        r = subprocess.run([str(exe), d], capture_output=True, text=True, env=env)
        assert r.returncode == 0, (env_extra, r.returncode, r.stderr)
        return [re.sub(r"^\[guest-log\] #\d+ tid=0024 ", "", l) for l in r.stderr.splitlines() if re.match(r"\[guest-log\] #\d+", l)]

    if cc.returncode == 0:
        body = run_exe({"MADEIRA_GUEST_LOG_LIMIT": "4000"})
        frames = [b for b in body if b.lstrip().startswith("at ") or b.startswith("(Filename:")]
        check("after an exception line its frames are kept (two blanks or three, and Unity's (Filename: ...) trailer)",
              body[:5] == ["Ups! There was an unhandled exception: NullReferenceException",
                           "NullReferenceException: Object reference not set to an instance of an object",
                           "  at A.B () [0x00000] in <filename unknown>:0", "   at C.D()", "(Filename: <filename unknown> Line: 0)"], body[:6])
        check("a frame with no exception line before it, or after a line of another kind, is not; a settings file stays out",
              not any("Lone.Frame" in b or "E.F ()" in b or "plain line" in b or "S.T ()" in b or "settings" in b for b in body), body)
        check("36 frame lines a process at most", len(frames) == 36 and len(body) == 2 + 20 + 36, (len(frames), len(body)))
        check("the frames count against the line budget", len(run_exe({"MADEIRA_GUEST_LOG_LIMIT": "5"})) == 5)
        check("MADEIRA_GUEST_LOG=0 turns it off; =all mirrors every line as before",
              run_exe({"MADEIRA_GUEST_LOG": "0"}) == [] and "a plain line ends the trace" in run_exe({"MADEIRA_GUEST_LOG": "all"}))

wf = (root / "build/obj/build-definition.txt").read_text()
check("the build runs this check", "python3 tests/host/check-guest-log-trace.py" in wf)
print("PASS: guest-log trace" if ok else "FAIL: guest-log trace")
raise SystemExit(0 if ok else 1)
