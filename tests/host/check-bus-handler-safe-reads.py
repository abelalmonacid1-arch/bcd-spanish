#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Night round 2026-11-11 (agent G6 S8; Maneater JFS9DW = DQ5RJD and VV9BZF, builds 611 and 634; also 0224CG and KDAAW0): BCD's own SIGBUS
handler read memory through LR - 4 by a plain load. After three SIGBUS faults that FEX handled, the fourth had LR = 0xc062000000000001 (the
bits of a double, not a return address); the load at 0xc061fffffffffffd faulted INSIDE bus_handler, segv_handler found no way out
("segv_handler SEGV #1: pc=... bus_handler+0x180 ... (virtual_handle_fault failed)") and the game's thread ended with no message.

The diagnostics of the fault handlers that read through a register of the interrupted thread (LR - 4, PC, x11, x17) now read through
ios_read_u32_or_zero / ios_read_u64_or_zero (mach_vm_read_overwrite): an address that is not canonical, not mapped or too low answers 0 and
the handler goes on to the normal path (execute fault, store emulation, setup_exception). The helpers are cut
out of signal_arm64_ios.c, compiled and run here.
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok = ok and bool(cond)


src = (R / "build/ntdll-unix/signal_arm64_ios.c").read_text()

# 1. the helpers, extracted -------------------------------------------------------------------------------------------------------------------------
m_rd = re.search(r"static int ios_wow_rd\( uint64_t a, void \*out, size_t n \)\n\{\n(.*?)\n\}\n", src, re.S)
m32 = re.search(r"static uint32_t ios_read_u32_or_zero\( uintptr_t a \)\n\{\n(.*?)\n\}\n", src, re.S)
m64 = re.search(r"static uint64_t ios_read_u64_or_zero\( uintptr_t a \)\n\{\n(.*?)\n\}\n", src, re.S)
check("ios_wow_rd, ios_read_u32_or_zero and ios_read_u64_or_zero are found in signal_arm64_ios.c", m_rd and m32 and m64)

# 2. the helpers, compiled and run --------------------------------------------------------------------------------------------------------
cc = shutil.which("clang") or shutil.which("cc")
if not cc or sys.platform != "darwin":
    print("note: no macOS host compiler; the runtime part is skipped")
elif m_rd and m32 and m64:
    prog = ("#include <mach/mach.h>\n#include <mach/mach_vm.h>\n#include <stdint.h>\n#include <stdio.h>\n#include <stdlib.h>\n"
            "#include <signal.h>\n#include <unistd.h>\n#include <sys/mman.h>\n#include <string.h>\n"
            + m_rd.group(0) + m32.group(0) + m64.group(0) + r'''
int main( void )
{
    long pg = sysconf( _SC_PAGESIZE );
    char *a = mmap( NULL, 3 * pg, PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0 );
    uint32_t *w = (uint32_t *)a;
    w[0] = 0xd63f0080; w[1] = 0x11223344;
    *(uint64_t *)(a + 16) = 0x1122334455667788ULL;
    munmap( a + 2 * pg, pg );                                  /* a hole after two mapped pages */
    mprotect( a + pg, pg, PROT_NONE );                         /* a PROT_NONE page */
    uintptr_t lr = 0xc062000000000001ULL;                       /* Maneater's LR */
    printf( "%08x %08x %08x %08x\n", ios_read_u32_or_zero( (uintptr_t)a ), ios_read_u32_or_zero( lr - 4 ),
            ios_read_u32_or_zero( 0x100000003ULL ), ios_read_u32_or_zero( (uintptr_t)a + pg ) );          /* mapped, wild, odd, PROT_NONE */
    printf( "%016llx %016llx %016llx %08x %08x\n", (unsigned long long)ios_read_u64_or_zero( (uintptr_t)a + 16 ),
            (unsigned long long)ios_read_u64_or_zero( lr ), (unsigned long long)ios_read_u64_or_zero( (uintptr_t)a + pg - 4 ),
            ios_read_u32_or_zero( 0 ), ios_read_u32_or_zero( 0x8000 ) );      /* mapped, wild, straddles into PROT_NONE, zero page, low */
    return 0;
}
''')
    with tempfile.TemporaryDirectory() as d:
        c = Path(d) / "t.c"
        c.write_text(prog)
        exe = Path(d) / "t"
        r = subprocess.run([cc, "-O1", "-o", str(exe), str(c)], capture_output=True, text=True)
        check("the extracted helpers compile on the host", r.returncode == 0)
        if r.returncode != 0:
            print(r.stderr[:2000])
        else:
            out = subprocess.run([str(exe)], capture_output=True, text=True)
            lines = out.stdout.split("\n")
            check("a mapped address reads its word; the wild LR - 4, an odd low address and a PROT_NONE page answer 0, with no signal",
                  out.returncode == 0 and lines[0].split() == ["d63f0080", "00000000", "00000000", "00000000"])
            check("64-bit: a mapped qword reads; the wild LR, a read that runs into PROT_NONE, the zero page and a low address answer 0",
                  out.returncode == 0 and lines[1].split() == ["1122334455667788", "0000000000000000", "0000000000000000", "00000000", "00000000"])

print("PASS: the fault handlers' register-derived reads are checked" if ok else "FAILED")
sys.exit(0 if ok else 1)
