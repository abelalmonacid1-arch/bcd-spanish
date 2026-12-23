#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""env.MADEIRA_KEYED_EVENT_PER_PROCESS: a child pseudo-process uses a keyed event of its own for a NULL handle; no Wine runs.

Control (Steam 870780; X49WBQ, QJAQK3, P0DERY, 6AG46N, build 592, iPhone16,2) and Slay the Spire 2 (GZFVM3, build 579) died on a read of 8 bytes of
code (0xa90453f3d10183ff, 0xe9010000000887c6) at the ARM64EC ntdll's +0x68008: Wine's RtlRunOnceComplete, walking the waiters of an InitOnce.
Its waiters are stack slots of threads that sleep in NtWaitForKeyedEvent( 0, ... ); the walk calls NtReleaseKeyedEvent( 0, ... ) on each. In
Control's register dump the release before the fault had returned x0 = 0xc0000024 (STATUS_OBJECT_TYPE_MISMATCH). A NULL handle is Wine's
process-global `keyed_event`, created once by start_main_thread; BCD runs every Windows process of a session as a pseudo-process of one unix
process and wine_ios_child_main never made a keyed event for a child, so the global holds the FIRST pseudo-process's handle number, which names
another object (or none) in a child's handle table: the wait returns at once, the waiter spins and leaves its frame, the release wakes nobody and
the walk reads the frame's new content.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=''):
    global ok
    print(('ok   ' if cond else 'FAIL ') + what + (('\n     ' + detail) if (detail and not cond) else ''))
    ok = ok and bool(cond)


# ---------------------------------------------------------------- 1. the header, compiled and run
header = root / 'build/ntdll-unix/ios_keyed_event.h'
cc = shutil.which('cc') or shutil.which('clang') or shutil.which('gcc')
harness = r'''
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "ios_keyed_event.h"

static int fails;
#define EXPECT(c, msg) do { if (!(c)) { printf("FAIL %s\n", msg); fails++; } } while (0)

int main(int argc, char **argv)
{
    struct ios_keyed_event_slot slots[IOS_KEYED_EVENT_SLOTS];
    int next = 0, i, en = ios_keyed_event_enabled();
    void *session = (void *)(uintptr_t)0x44;
    char *pebs = (char *)(uintptr_t)0x7000000000ULL;      /* PEB addresses: only compared */

    memset( slots, 0, sizeof(slots) );
    printf("enabled=%d\n", en);

    /* nothing recorded: everything is the session's */
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, pebs, session, en ) == session, "empty table" );
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, NULL, session, en ) == session, "NULL peb" );

    /* a record */
    EXPECT( ios_keyed_event_store( slots, IOS_KEYED_EVENT_SLOTS, &next, pebs, (void *)(uintptr_t)0x84 ) == 0, "first record in slot 0" );
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, pebs, session, en ) == (en ? (void *)(uintptr_t)0x84 : session), "recorded process" );
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, pebs + 0x10000, session, en ) == session, "another process" );
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, NULL, session, en ) == session, "NULL peb with a record" );
    /* `enabled` passed as 0 is the switch off whatever the table holds (what ios_keyed_event() does before it looks) */
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, pebs, session, 0 ) == session, "switch off beats the table" );

    /* the same PEB again (its address was reused): overwritten, same slot */
    EXPECT( ios_keyed_event_store( slots, IOS_KEYED_EVENT_SLOTS, &next, pebs, (void *)(uintptr_t)0x88 ) == 0, "same PEB overwrites slot 0" );
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, pebs, session, 1 ) == (void *)(uintptr_t)0x88, "overwritten handle" );

    /* a NULL peb or handle is not stored */
    EXPECT( ios_keyed_event_store( slots, IOS_KEYED_EVENT_SLOTS, &next, NULL, (void *)(uintptr_t)0x8c ) == -1, "NULL peb not stored" );
    EXPECT( ios_keyed_event_store( slots, IOS_KEYED_EVENT_SLOTS, &next, pebs + 0x20000, NULL ) == -1, "NULL handle not stored" );

    /* drop */
    EXPECT( ios_keyed_event_drop( slots, IOS_KEYED_EVENT_SLOTS, pebs ) == 1, "drop finds the record" );
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, pebs, session, 1 ) == session, "dropped process is the session's" );
    EXPECT( ios_keyed_event_drop( slots, IOS_KEYED_EVENT_SLOTS, pebs ) == 0, "second drop finds nothing" );
    EXPECT( ios_keyed_event_drop( slots, IOS_KEYED_EVENT_SLOTS, NULL ) == 0, "drop of NULL" );

    /* fill all 64 slots with distinct processes, then one more: round robin from slot 0 */
    memset( slots, 0, sizeof(slots) ); next = 0;
    for (i = 0; i < IOS_KEYED_EVENT_SLOTS; i++)
        EXPECT( ios_keyed_event_store( slots, IOS_KEYED_EVENT_SLOTS, &next, pebs + (i + 1) * 0x10000, (void *)(uintptr_t)(0x100 + 4 * i) ) == i, "free slots in order" );
    EXPECT( ios_keyed_event_store( slots, IOS_KEYED_EVENT_SLOTS, &next, pebs + 0x900000, (void *)(uintptr_t)0x900 ) == 0, "full: slot 0 goes first" );
    EXPECT( ios_keyed_event_store( slots, IOS_KEYED_EVENT_SLOTS, &next, pebs + 0xA00000, (void *)(uintptr_t)0xA00 ) == 1, "full: then slot 1" );
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, pebs + 0x900000, session, 1 ) == (void *)(uintptr_t)0x900, "the new one is found" );
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, pebs + 0x10000, session, 1 ) == session, "the replaced one is the session's" );
    EXPECT( ios_keyed_event_pick( slots, IOS_KEYED_EVENT_SLOTS, pebs + 3 * 0x10000, session, 1 ) == (void *)(uintptr_t)0x108, "an untouched one keeps its own" );
    for (i = 0; i < IOS_KEYED_EVENT_SLOTS + 3; i++) ios_keyed_event_store( slots, IOS_KEYED_EVENT_SLOTS, &next, pebs + 0xB00000 + i * 0x10000, (void *)(uintptr_t)0xB00 );
    EXPECT( next >= 0 && next < IOS_KEYED_EVENT_SLOTS, "the round robin index stays inside the table" );

    printf(fails ? "FAILED %d\n" : "all ok\n", fails);
    return fails != 0;
}
'''
tmp = Path(tempfile.mkdtemp(prefix='keyed-event-check-'))
if not cc:
    check('a C compiler is at hand', False)
else:
    (tmp / 'h.c').write_text(harness)
    b = subprocess.run([cc, '-std=gnu11', '-O1', '-Wall', '-Werror', '-I', str(header.parent), '-o', str(tmp / 'h'), str(tmp / 'h.c')],
                       capture_output=True, text=True)
    check('ios_keyed_event.h compiles on the host', b.returncode == 0, b.stderr[-1500:])
    if b.returncode == 0:
        for value, want in ((None, 0), ('0', 0), ('', 0), ('2', 0), ('yes', 0), ('11', 0), (' 1', 0), ('1', 1)):
            env = {k: v for k, v in os.environ.items() if k != 'MADEIRA_KEYED_EVENT_PER_PROCESS'}
            if value is not None:
                env['MADEIRA_KEYED_EVENT_PER_PROCESS'] = value
            r = subprocess.run([str(tmp / 'h')], env=env, capture_output=True, text=True)
            label = 'unset' if value is None else repr(value)
            check('switch %s: enabled=%d and every table case behaves' % (label, want),
                  r.returncode == 0 and ('enabled=%d' % want) in r.stdout and 'all ok' in r.stdout, r.stdout[-800:] + r.stderr[-400:])
shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- 2. the auto-tune rule's offsets are still the two loops of the committed ntdll
# runonce-stale-waiter-keyed-event names ntdll.dll+0x68008 / +0x680a8 (the ARM64EC ntdll.dll of builds 579 to 1022, whose logs are the
# fixtures); runonce-stale-waiter-keyed-event-ntdll-1023 takes +0x6ab..., where the loops are in BCD 0.1.1023's ntdll.dll (+0x6ab14 / +0x6abb0)
# and in the one this build ships (+0x6ab1c / +0x6abb8). A rebuilt ntdll can move them silently: both must be `ldr x19, [x1]` (0xf9400033),
# the load of the waiter list, in the shipped file.
def pe_word_at_rva(path, rva):
    import struct
    d = path.read_bytes()
    pe = struct.unpack_from('<I', d, 0x3c)[0]
    nsec = struct.unpack_from('<H', d, pe + 6)[0]
    opt = struct.unpack_from('<H', d, pe + 20)[0]
    sec = pe + 24 + opt
    for i in range(nsec):
        vsize, va, raw_size, raw_off = struct.unpack_from('<IIII', d, sec + i * 40 + 8)   # VirtualSize, VirtualAddress, SizeOfRawData, PointerToRawData
        if va <= rva < va + max(vsize, raw_size):
            return struct.unpack_from('<I', d, raw_off + rva - va)[0]
    return None
ntdll = root / 'app/Madeira/arm64ec-windows/ntdll.dll'
words = [pe_word_at_rva(ntdll, rva) if ntdll.is_file() else None for rva in (0x6ab1c, 0x6abb8)]
check('the shipped ARM64EC ntdll.dll has `ldr x19, [x1]` at +0x6ab1c and +0x6abb8 (the -ntdll-1023 rule\'s two loops)',
      words == [0xf9400033, 0xf9400033], str([hex(w) if w is not None else None for w in words]))


print('PASS: keyed event per process' if ok else 'FAIL: keyed event per process')
sys.exit(0 if ok else 1)
