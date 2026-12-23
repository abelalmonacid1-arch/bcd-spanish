#!/usr/bin/env python3
"""The always-on monitors stay off the game's cores (build/ntdll-unix); no Wine runs.

Compiles the production ios_warmer_sweep_cycles (virtual_ios.c) and
ios_xp_name_native (server_ios.c) against stubs:
  - the warmer's sweep interval is 30 cycles (~1 min) by default,
    MADEIRA_WARMER_SWEEP_CYCLES picks another count, nonsense falls back to 30;
  - a native thread is named once in [xp-names], however often it is busy.
"""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
virt = (root / 'build/ntdll-unix/virtual_ios.c').read_text()
srv = (root / 'build/ntdll-unix/server_ios.c').read_text()

def function(source, signature):
    body = source[source.index(signature):]
    return body[:body.index('\n}\n') + 3]

sweep = function(virt, 'static unsigned ios_warmer_sweep_cycles( void )')
name = function(srv, 'static void ios_xp_name_native( pthread_t pt, uint64_t tid )')

harness = r'''
#define _GNU_SOURCE
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int lines;
static char last[256];
static void wine_log_write( const char *fmt, ... )
{
    va_list ap; va_start( ap, fmt ); vsnprintf( last, sizeof(last), fmt, ap ); va_end( ap ); lines++;
}
''' + sweep + name + r'''
int main( int argc, char **argv )
{
    unsigned want = (unsigned)atoi( argv[1] );
    unsigned every = ios_warmer_sweep_cycles();
    (void)argc;
    if (every != want) { fprintf( stderr, "cycles %u, wanted %u\n", every, want ); return 1; }
#ifdef __APPLE__
    pthread_setname_np( "probe-me" );   /* macOS: names the calling thread, one argument */
#else
    pthread_setname_np( pthread_self(), "probe-me" );
#endif
    ios_xp_name_native( pthread_self(), 981493 );
    ios_xp_name_native( pthread_self(), 981493 );
    ios_xp_name_native( pthread_self(), 981492 );
    if (lines != 2 || !strstr( last, "m981492 \"probe-me\"" )) { fprintf( stderr, "names: %d '%s'\n", lines, last ); return 1; }
    return 0;
}
'''

with tempfile.TemporaryDirectory() as tmp:
    c = Path(tmp) / 'cadence.c'
    c.write_text(harness)
    exe = Path(tmp) / 'cadence'
    subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Werror', '-Wno-unused-function', '-pthread',
                    str(c), '-o', str(exe)], check=True)
    base = dict(os.environ)
    base.pop('MADEIRA_WARMER_SWEEP_CYCLES', None)
    for value, want in ((None, 30), ('5', 5), ('60', 60), ('0', 30), ('junk', 30)):
        env = dict(base, **({'MADEIRA_WARMER_SWEEP_CYCLES': value} if value is not None else {}))
        out = subprocess.run([str(exe), str(want)], capture_output=True, text=True, env=env)
        assert out.returncode == 0, out.stderr
        print(f'PASS: MADEIRA_WARMER_SWEEP_CYCLES={value}: every {want} cycles')

print('PASS: a native thread is named once in [xp-names]')
