#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
"""x18 trampolines start on the 16 KB page after a .data-shifted image.

vkd3d-proton's d3d12.dll (image 0x24000, .data shifted +0x2000) had its trampolines on the image's last 16 KB page,
which holds .data and is mapped without exec, so the first patched instruction faulted. Compiles
ios_jit_data_align_delta and ios_jit_tramp_offset from build/ntdll-unix/virtual_ios.c and places images of many sizes
and .data offsets with them.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "build/ntdll-unix/virtual_ios.c").read_text()


def function(signature):
    start = SOURCE.index(signature + "\n{")
    return SOURCE[start:SOURCE.index("\n}\n", start) + 3]


HARNESS = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stddef.h>
typedef struct { unsigned short e_magic, pad[29]; int e_lfanew; } IMAGE_DOS_HEADER;
typedef struct { unsigned short Machine, NumberOfSections; unsigned int t, s, n; unsigned short SizeOfOptionalHeader, c; } IMAGE_FILE_HEADER;
typedef struct { unsigned int Signature; IMAGE_FILE_HEADER FileHeader; } IMAGE_NT_HEADERS;
typedef struct { char Name[8]; union { unsigned int VirtualSize; } Misc; unsigned int VirtualAddress, r[5], Characteristics; } IMAGE_SECTION_HEADER;
#define IMAGE_DOS_SIGNATURE 0x5a4d
#define IMAGE_NT_SIGNATURE 0x4550
#define IMAGE_SCN_MEM_WRITE 0x80000000u
#define IMAGE_FIRST_SECTION(nt) ((IMAGE_SECTION_HEADER *)((char *)&(nt)->FileHeader + sizeof(IMAGE_FILE_HEADER) + (nt)->FileHeader.SizeOfOptionalHeader))
@CODE@
static const size_t P = 0x4000;
static char header[0x1000] __attribute__((aligned(16)));

static size_t delta_of( unsigned int data_rva, size_t size )
{
    IMAGE_DOS_HEADER *dos = (void *)header;
    IMAGE_NT_HEADERS *nt = (void *)(header + 0x40);
    IMAGE_SECTION_HEADER *sec;
    memset( header, 0, sizeof(header) );
    dos->e_magic = IMAGE_DOS_SIGNATURE;
    dos->e_lfanew = 0x40;
    nt->Signature = IMAGE_NT_SIGNATURE;
    nt->FileHeader.NumberOfSections = 2;
    nt->FileHeader.SizeOfOptionalHeader = 0xf0;
    sec = IMAGE_FIRST_SECTION( nt );
    sec[0].VirtualAddress = 0x1000; sec[0].Misc.VirtualSize = 0x1000;
    sec[1].VirtualAddress = data_rva; sec[1].Misc.VirtualSize = 0x1000; sec[1].Characteristics = IMAGE_SCN_MEM_WRITE;
    return ios_jit_data_align_delta( header, size );
}

int main(void)
{
    unsigned int shifted = 0, shared = 0;
    size_t size, data;
    for (size = 0x4000; size <= 0x40000; size += 0x1000)
        for (data = 0x2000; data < size; data += 0x1000)
        {
            const size_t base = 0xdf38000, tramps = 2 * P;
            size_t delta = delta_of( data, size ), image_alloc = (size + P - 1) & ~(P - 1);
            size_t end = base + image_alloc + tramps + (delta ? P : 0);     /* the pool allocation */
            size_t off = base + delta, at = ios_jit_tramp_offset( off, image_alloc, delta );
            assert( !((off + data) & (P - 1)) );                            /* .data on its own page */
            assert( !(at & (P - 1)) );
            assert( at / P > (off + size - 1) / P );                        /* past the image's last page */
            assert( at + tramps <= end );
            if (!delta) assert( at == off + image_alloc );
            shifted += delta != 0;
            shared += delta && (off + image_alloc) / P == (off + size - 1) / P;
        }
    assert( delta_of( 0x22000, 0x24000 ) == 0x2000 );                       /* d3d12.dll's layout */
    assert( ios_jit_tramp_offset( 0xdf3a000, 0x24000, 0x2000 ) == 0xdf60000 );
    assert( shifted && shared );
    printf( "PASS: %u shifted layouts, %u of them would share the image's last page without the alignment\n", shifted, shared );
    return 0;
}
'''

code = function("static size_t ios_jit_data_align_delta( const void *image_base, size_t image_size )") + \
    function("static size_t ios_jit_tramp_offset( size_t offset, size_t image_alloc, size_t data_delta )")
with tempfile.TemporaryDirectory() as directory:
    c, exe = Path(directory, "t.c"), Path(directory, "t")
    c.write_text(HARNESS.replace("@CODE@", code))
    subprocess.run(["cc", "-std=gnu11", "-g", "-Wall", "-Werror", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                    str(c), "-o", str(exe)], check=True)
    sys.exit(subprocess.run([str(exe)]).returncode)
