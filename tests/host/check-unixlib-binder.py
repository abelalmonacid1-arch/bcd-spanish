#!/usr/bin/env python3
# Portions copyright 2026 Jelly-RayTian: code taken from https://github.com/willfaust/Madeira (pull request #400)
# under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""Unix-library binder by caller bitness (virtual_ios.c load_builtin_unixlib); no Wine runs.

Compiles the production ios_module_export_name and ios_bind_unixlib_table against
synthetic PE32 and PE32+ headers: both layouts are named from their own export directory, a
64-bit caller always gets the 64-bit table, and a 32-bit caller without a wow64 table is refused
with STATUS_NOT_SUPPORTED.
"""
from pathlib import Path
import subprocess, tempfile

root = Path(__file__).resolve().parents[2]
src = (root / "build/ntdll-unix/virtual_ios.c").read_text()

def function(source, start):
    a = source.index(start); b = source.index("{", a); depth = 1; c = b + 1
    while depth:
        depth += (source[c] == "{") - (source[c] == "}"); c += 1
    return source[a:c]

# ---- behaviour of the helpers
names = function(src, "static const char *ios_module_export_name( const void *module )")
bind = function(src, "static NTSTATUS ios_bind_unixlib_table(")
harness = r"""
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
typedef uint8_t BYTE; typedef uint16_t WORD; typedef uint32_t DWORD; typedef uint64_t ULONGLONG;
typedef int BOOL; typedef int NTSTATUS;
#define STATUS_SUCCESS 0
#define STATUS_NOT_SUPPORTED ((NTSTATUS)0xc00000bb)
#define IMAGE_DOS_SIGNATURE 0x5a4d
#define IMAGE_NT_SIGNATURE 0x00004550
#define IMAGE_NT_OPTIONAL_HDR32_MAGIC 0x10b
#define IMAGE_NT_OPTIONAL_HDR64_MAGIC 0x20b
#define IMAGE_DIRECTORY_ENTRY_EXPORT 0
#define dprintf(fd, ...) fprintf( stderr, __VA_ARGS__ )
typedef struct { WORD e_magic; WORD pad[29]; int32_t e_lfanew; } IMAGE_DOS_HEADER;
typedef struct { DWORD VirtualAddress, Size; } IMAGE_DATA_DIRECTORY;
typedef struct { WORD Machine, NumberOfSections; DWORD TimeDateStamp, PointerToSymbolTable, NumberOfSymbols;
                 WORD SizeOfOptionalHeader, Characteristics; } IMAGE_FILE_HEADER;
typedef struct { WORD Magic; BYTE MajorLinkerVersion, MinorLinkerVersion;
                 DWORD SizeOfCode, SizeOfInitializedData, SizeOfUninitializedData, AddressOfEntryPoint, BaseOfCode, BaseOfData;
                 DWORD ImageBase, SectionAlignment, FileAlignment; WORD v[6]; DWORD Win32VersionValue, SizeOfImage,
                 SizeOfHeaders, CheckSum; WORD Subsystem, DllCharacteristics; DWORD s[4]; DWORD LoaderFlags,
                 NumberOfRvaAndSizes; IMAGE_DATA_DIRECTORY DataDirectory[16]; } IMAGE_OPTIONAL_HEADER32;
typedef struct { WORD Magic; BYTE MajorLinkerVersion, MinorLinkerVersion;
                 DWORD SizeOfCode, SizeOfInitializedData, SizeOfUninitializedData, AddressOfEntryPoint, BaseOfCode;
                 ULONGLONG ImageBase; DWORD SectionAlignment, FileAlignment; WORD v[6]; DWORD Win32VersionValue,
                 SizeOfImage, SizeOfHeaders, CheckSum; WORD Subsystem, DllCharacteristics; ULONGLONG s[4];
                 DWORD LoaderFlags, NumberOfRvaAndSizes; IMAGE_DATA_DIRECTORY DataDirectory[16]; } IMAGE_OPTIONAL_HEADER64;
typedef struct { DWORD Signature; IMAGE_FILE_HEADER FileHeader; IMAGE_OPTIONAL_HEADER32 OptionalHeader; } IMAGE_NT_HEADERS32;
typedef struct { DWORD Signature; IMAGE_FILE_HEADER FileHeader; IMAGE_OPTIONAL_HEADER64 OptionalHeader; } IMAGE_NT_HEADERS64;
typedef struct { DWORD Characteristics, TimeDateStamp; WORD MajorVersion, MinorVersion; DWORD Name, Base,
                 NumberOfFunctions, NumberOfNames, AddressOfFunctions, AddressOfNames, AddressOfNameOrdinals; } IMAGE_EXPORT_DIRECTORY;
_Static_assert(__builtin_offsetof(IMAGE_NT_HEADERS32, OptionalHeader.DataDirectory) == 0x78, "PE32 layout");
_Static_assert(__builtin_offsetof(IMAGE_NT_HEADERS64, OptionalHeader.DataDirectory) == 0x88, "PE32+ layout");
""" + names + "\n" + bind + r"""
static unsigned char img[2][0x2000];
static void make( unsigned char *m, int pe32plus, const char *name, DWORD resource_rva ) {
    IMAGE_DOS_HEADER *dos = (void *)m; IMAGE_EXPORT_DIRECTORY *exp = (void *)(m + 0x1000);
    dos->e_magic = IMAGE_DOS_SIGNATURE; dos->e_lfanew = 0x80;
    if (pe32plus) { IMAGE_NT_HEADERS64 *nt = (void *)(m + 0x80); nt->Signature = IMAGE_NT_SIGNATURE;
        nt->OptionalHeader.Magic = IMAGE_NT_OPTIONAL_HDR64_MAGIC; nt->OptionalHeader.SizeOfImage = 0x2000;
        nt->OptionalHeader.NumberOfRvaAndSizes = 16; nt->OptionalHeader.DataDirectory[0].VirtualAddress = 0x1000;
        nt->OptionalHeader.DataDirectory[2].VirtualAddress = resource_rva; }
    else { IMAGE_NT_HEADERS32 *nt = (void *)(m + 0x80); nt->Signature = IMAGE_NT_SIGNATURE;
        nt->OptionalHeader.Magic = IMAGE_NT_OPTIONAL_HDR32_MAGIC; nt->OptionalHeader.SizeOfImage = 0x2000;
        nt->OptionalHeader.NumberOfRvaAndSizes = 16; nt->OptionalHeader.DataDirectory[0].VirtualAddress = 0x1000;
        nt->OptionalHeader.DataDirectory[2].VirtualAddress = resource_rva; }
    exp->Name = 0x1100; strcpy( (char *)m + 0x1100, name );
}
int main( void ) {
    static const int t64[4], twow[4];
    const void *funcs = NULL;
    make( img[0], 1, "ws2_32.dll", 0 );
    make( img[1], 0, "winemetal.dll", 0 );    /* PE32 without a resource directory: the old parse read 0 */
    printf( "%s %s\n", ios_module_export_name( img[0] ), ios_module_export_name( img[1] ) );
    if (ios_bind_unixlib_table( img[0], "x", 0, t64, NULL, &funcs ) || funcs != t64) return 3;
    funcs = NULL;
    if (ios_bind_unixlib_table( img[0], "x", 1, t64, NULL, &funcs ) != STATUS_NOT_SUPPORTED || funcs) return 4;
    if (ios_bind_unixlib_table( img[0], "x", 1, t64, twow, &funcs ) || funcs != twow) return 5;
    puts( "bind ok" );
    return 0;
}
"""
with tempfile.TemporaryDirectory() as t:
    c = Path(t) / "binder.c"; c.write_text(harness)
    exe = Path(t) / "binder"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wno-unused-function", "-fsanitize=address,undefined",
                    str(c), "-o", str(exe)], check=True)
    out = subprocess.run([str(exe)], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.split() == ["ws2_32.dll", "winemetal.dll", "bind", "ok"], out.stdout
print("PASS: PE32 and PE32+ images are named from their own export directory; 64-bit callers get the 64-bit table, 32-bit callers without a wow64 table are refused")
