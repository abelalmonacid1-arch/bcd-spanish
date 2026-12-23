#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Russell Barton
"""env.MADEIRA_WOA_RECHECK = 1: an infinite RtlWaitOnAddress re-checks its entry every second (the wine submodule's
dlls/ntdll/sync.c and dlls/ntdll/unix/sync.c, marked "madeira-bcd woa-recheck").

Why: Ubisoft Connect's browser (upc.exe, 32-bit) stopped in 2 of 11 Far Cry 3 starts with threads parked for 80-100 s on
SRW locks that were free; a waker removes the waiter's entry and then alerts the thread, and an alert that never arrives
leaves the waiter asleep for good.
"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
pe_path, ux_path = root / "wine/dlls/ntdll/sync.c", root / "wine/dlls/ntdll/unix/sync.c"
for p in (pe_path, ux_path):
    if not p.is_file():
        print(f"FAIL: {p.relative_to(root)} missing (check out the wine submodule)")
        sys.exit(1)
cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
ok = True


def check(what, cond, detail=""):
    global ok
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)[:2000]) if detail and not cond else ""))
    ok = ok and bool(cond)


MARKER = "madeira-bcd woa-recheck"
PE_HEAD = """/***********************************************************************
 *           RtlWaitOnAddress   (NTDLL.@)
 */
NTSTATUS WINAPI RtlWaitOnAddress( const void *addr, const void *cmp, SIZE_T size,
                                  const LARGE_INTEGER *timeout )
{"""

pe, ux = pe_path.read_text(), ux_path.read_text()


def cut(text, start, end="\n}\n"):
    at = text.index(start)
    return text[at:text.index(end, at) + len(end)]


# ---------------------------------------------------------------- the PE side
fn = cut(pe, PE_HEAD)
_h = pe.index("#ifdef __i386__\n/* " + MARKER)
helper = pe[_h:pe.index("\n#endif\n", _h) + len("\n#endif\n")]
structs = cut(pe, "struct futex_entry\n{", "\n};\n") + cut(pe, "struct futex_queue\n{", "\n};\n")
spin = cut(pe, "static void spin_lock( LONG *lock )") + cut(pe, "static void spin_unlock( LONG *lock )")
cmpf = cut(pe, "static BOOL compare_addr( const void *addr, const void *cmp, SIZE_T size )")
# the harness stands in for the i386 build; the host printf has %zu where Wine's debug printf has %Iu
i386 = lambda t: t.replace("#ifdef __i386__", "#if 1   /* the harness stands in for the i386 build */").replace("%Iu", "%zu")

HEAD = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int32_t NTSTATUS, LONG; typedef uint32_t DWORD, ULONG; typedef unsigned char UCHAR; typedef unsigned short USHORT;
typedef uint64_t ULONG64; typedef int64_t LONGLONG; typedef size_t SIZE_T; typedef uintptr_t ULONG_PTR; typedef int BOOL;
typedef union { struct { DWORD LowPart; LONG HighPart; } u; LONGLONG QuadPart; } LARGE_INTEGER;
#define WINAPI
#define TRUE 1
#define FALSE 0
#define STATUS_SUCCESS ((NTSTATUS)0)
#define STATUS_TIMEOUT ((NTSTATUS)0x102)
#define STATUS_ALERTED ((NTSTATUS)0x101)
#define STATUS_INVALID_PARAMETER ((NTSTATUS)0xc000000d)
struct list { struct list *next, *prev; };
static void list_init( struct list *l ) { l->next = l->prev = l; }
static void list_add_tail( struct list *l, struct list *e ) { e->next = l; e->prev = l->prev; l->prev->next = e; l->prev = e; }
static void list_remove( struct list *e ) { e->next->prev = e->prev; e->prev->next = e->next; }
#define InterlockedCompareExchange(p, x, c) __sync_val_compare_and_swap( (p), (c), (x) )
#define InterlockedExchange(p, x) __sync_lock_test_and_set( (p), (x) )
#define InterlockedIncrement(p) __sync_add_and_fetch( (p), 1 )
#define InterlockedIncrement64(p) __sync_add_and_fetch( (p), 1 )
static inline void *ReadPointerAcquire( void *const volatile *p ) { return __atomic_load_n( p, __ATOMIC_ACQUIRE ); }
static inline void WritePointerRelease( void *volatile *p, void *v ) { __atomic_store_n( p, v, __ATOMIC_RELEASE ); }
#define YieldProcessor() do { } while (0)
#define TRACE(...) do { } while (0)
#include <stdarg.h>
/* Wine's debug printf: not format-checked against host types (BCD's own diagnostic lines in RtlWaitOnAddress use Wine's
 * LONG sizes; they only run for marked threads, never here) */
static int n_log; static char last_log[256];
static void err_log( const char *fmt, ... ) { va_list a; va_start( a, fmt ); vsnprintf( last_log, sizeof(last_log), fmt, a ); va_end( a ); n_log++; fputs( last_log, stderr ); }
#define ERR(...) err_log( __VA_ARGS__ )
static const char *debugstr_timeout( const LARGE_INTEGER *t ) { return t ? "fin" : "INF"; }
static DWORD GetCurrentThreadId( void ) { return 0x58; }
static struct { void *Instrumentation[16]; struct { void *UniqueThread; } ClientId; } teb;
#define NtCurrentTeb() (&teb)
'''
HEAD += r'''
static struct { long long woa_waits; } ios_xp_nt;
static const void *ios_pump_wait_addr, *ios_pump_wait_queue;
static void ios_srw_dump_park( const void *a ) { (void)a; }
'''
QUEUE = r'''
static struct futex_queue the_queue, futex_queues[1];
static struct futex_queue *get_futex_queue( const void *addr ) { (void)addr; return &the_queue; }
'''
TESTS = r'''
/* the scripted NtWaitForAlertByThreadId: what the "kernel" does at each call */
enum { WAKE, LOST, CHANGE, SLEEP };
static int script[64], n_calls; static LONGLONG seen[64]; static const LARGE_INTEGER *seen_ptr[64];
static ULONG word;
static void dequeue_all( void )   /* RtlWakeAddressAll's removal, without the alert */
{
    struct list *e = the_queue.queue.next;
    while (e != &the_queue.queue) { struct list *n = e->next; ((struct futex_entry *)e)->addr = NULL; list_remove( e ); e = n; }
}
NTSTATUS NtWaitForAlertByThreadId( const void *addr, const LARGE_INTEGER *timeout )
{
    int i = n_calls++;
    (void)addr;
    seen[i] = timeout ? timeout->QuadPart : 0; seen_ptr[i] = timeout;
    if (i >= 60) abort();   /* a wait that never ends */
    switch (script[i])
    {
    case WAKE: dequeue_all(); return STATUS_ALERTED;
    case LOST: dequeue_all(); return STATUS_TIMEOUT;
    case CHANGE: word++; return STATUS_TIMEOUT;
    default: return STATUS_TIMEOUT;
    }
}
static int fails;
#define T(c) do { if (!(c)) { printf( "FAIL line %d: %s\n", __LINE__, #c ); fails++; } } while (0)
static int queued( void ) { return the_queue.queue.next && the_queue.queue.next != &the_queue.queue; }
static void reset( const int *s, int n ) { int i; for (i = 0; i < 64; i++) script[i] = i < n ? s[i] : WAKE; n_calls = 0; n_log = 0; word = 7; last_log[0] = 0; }

int main( void )
{
    ULONG cmp = 7;
    LARGE_INTEGER t;
    int i;

    { static const int s[] = { WAKE }; reset( s, 1 ); }
    T( RtlWaitOnAddress( &word, &cmp, 4, NULL ) == STATUS_SUCCESS && n_calls == 1 && seen[0] == -10000001 && !n_log && !queued() );
    { static const int s[] = { LOST }; reset( s, 1 ); }
    T( RtlWaitOnAddress( &word, &cmp, 4, NULL ) == STATUS_SUCCESS && n_calls == 1 && n_log == 1 && strstr( last_log, "after 1 s: dequeued" ) && !queued() );
    { static const int s[] = { SLEEP, CHANGE, SLEEP, WAKE }; reset( s, 4 ); }
    T( RtlWaitOnAddress( &word, &cmp, 4, NULL ) == STATUS_SUCCESS && n_calls == 4 && !n_log && !queued() );
    { static const int s[] = { SLEEP, SLEEP, SLEEP, SLEEP, SLEEP, WAKE }; reset( s, 6 ); }
    T( RtlWaitOnAddress( &word, &cmp, 4, NULL ) == STATUS_SUCCESS && n_calls == 6 && !n_log && !queued() );
    for (i = 0; i < 6; i++) T( seen[i] == -10000001 );
    { static const int s[] = { SLEEP }; reset( s, 1 ); }
    t.QuadPart = -500000;
    T( RtlWaitOnAddress( &word, &cmp, 4, &t ) == STATUS_TIMEOUT && n_calls == 1 && seen_ptr[0] == &t && !n_log && !queued() );
    { static const int s[] = { WAKE }; reset( s, 1 ); }
    cmp = 8;
    T( RtlWaitOnAddress( &word, &cmp, 4, NULL ) == STATUS_SUCCESS && n_calls == 0 );
    cmp = 7;
    { static const int s[] = { LOST }; int total = 0; for (i = 0; i < 40; i++) { reset( s, 1 ); RtlWaitOnAddress( &word, &cmp, 4, NULL ); total += n_log; } T( total == 32 - 1 ); }   /* one line above, then 31 more: 32 per process */
    puts( fails ? "FAILED" : "ok" );
    return fails != 0;
}
'''


def build_and_run(src, tmp, name, sanitize):
    c, exe = Path(tmp) / f"{name}.c", Path(tmp) / name
    c.write_text(src)
    flags = [cc, "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-unused-parameter"]
    if sanitize:
        flags += ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-fno-omit-frame-pointer"]
    r = subprocess.run(flags + ["-o", str(exe), str(c)], capture_output=True, text=True)
    if r.returncode:
        return None, r.stderr
    try:
        p = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired as e:   # a hang is a failure too (a broken queue can loop forever instead of faulting)
        return subprocess.CompletedProcess(e.cmd, 124, "", "timed out after 20 s"), "timed out after 20 s"
    return p, p.stdout + p.stderr


pe_src = HEAD + structs + spin + cmpf + QUEUE + "NTSTATUS NtWaitForAlertByThreadId( const void *addr, const LARGE_INTEGER *timeout );\n" \
         + i386(helper) + i386(fn) + TESTS
with tempfile.TemporaryDirectory() as tmp:
    for label, san in (("strict (-Wall -Wextra -Werror)", False), ("AddressSanitizer + UndefinedBehaviorSanitizer", True)):
        r, out = build_and_run(pe_src, tmp, "pe_san" if san else "pe", san)
        check(f"RtlWaitOnAddress with the re-check compiles and behaves as documented, {label}", r is not None and r.returncode == 0, out)

# ---------------------------------------------------------------- the unix switch
_u = ux.index("/* " + MARKER + " (")
ux_helper = ux[_u:ux.index("\n}\n", ux.index("static int madeira_woa_recheck(void)", _u)) + 3]
UXH = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
''' + ux_helper + r'''
int main( int argc, char **argv )
{
    if (argc > 1) { printf( "%d\n", madeira_woa_recheck() ); return 0; }
    return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
    r, out = build_and_run(UXH, tmp, "ux", True)
    check("madeira_woa_recheck() from unix/sync.c compiles", r is not None and r.returncode == 0, out)
    if r is not None and r.returncode == 0:
        exe = Path(tmp) / "ux"
        got = {}
        for val in (None, "", "1", "0", "11", "true"):
            env = dict(os.environ)
            env.pop("MADEIRA_WOA_RECHECK", None)
            if val is not None:
                env["MADEIRA_WOA_RECHECK"] = val
            got[val] = subprocess.run([str(exe), "switch"], capture_output=True, text=True, env=env).stdout.strip()
        check("the switch: only '1' turns it on", got == {None: "0", "": "0", "1": "1", "0": "0", "11": "0", "true": "0"}, got)

print("PASS: woa-recheck" if ok else "FAILED: woa-recheck")
sys.exit(0 if ok else 1)
