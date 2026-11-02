#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
"""An image based between 4 GB and the start of the task's address space runs through a window.

The DirectX redistributable's x64 helper (64 KB, relocations stripped, base 0x100000000) cannot be mapped at its base: iOS
starts the address space a slide above 4 GB. Compiles ntdll's window table (build/ntdll-unix/signal_arm64_ios.c) over a
model of that address space, its push to FEX (virtual_ios.c), and FEX's window table (build/src/fex-xtajit64,
IosJitAlias.cpp) behind it. MADEIRA_SUBFLOOR_HIGH=0 restores the 4 GB limit.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
signal = (ROOT / "build/ntdll-unix/signal_arm64_ios.c").read_text()
virtual = (ROOT / "build/ntdll-unix/virtual_ios.c").read_text()
fex = (ROOT / "build/src/fex-xtajit64/Source/Windows/ARM64EC/IosJitAlias.cpp").read_text()


def cut(text, first, last):
    start = text.index(first)
    return text[start:text.index(last, start)]


def function(text, signature):
    start = text.index(signature + "\n{")
    return text[start:text.index("\n}\n", start) + 3]


ntdll = cut(signal, "#define IOS_SUBFLOOR_MAX 32", "void ios_subfloor_release_owner( void *owner );") + \
    function(signal, "static uintptr_t ios_subfloor_translate( uint64_t addr, void *peb )") + \
    cut(virtual, "void ios_push_subfloor_window( unsigned long long low_base,", "\n}\n") + "\n}\n"
start = fex.index("void BTCpu64IosAddAliasMapping(")
table = cut(fex, "static constexpr uint64_t kIosSubfloorFloor", "/* ======================= end ml951") + \
    fex[start:fex.index("  int count = g_EntryCount;", start)] + "  Aliases++;\n}\n"

HARNESS = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <pthread.h>
#define dprintf(...) ((void)0)
#define fprintf(...) ((void)0)
typedef uint64_t mach_vm_address_t, mach_vm_size_t;
typedef int kern_return_t;
enum { KERN_SUCCESS = 0, KERN_INVALID_ADDRESS = 1, KERN_NO_SPACE = 3, VM_FLAGS_FIXED = 0 };
static const uint64_t Floor = 0x102454000;       // measured on a device
static int Live;
static int mach_task_self() { return 0; }
static kern_return_t mach_vm_allocate(int, mach_vm_address_t* a, mach_vm_size_t size, int) {
  if (*a < Floor) return KERN_INVALID_ADDRESS;
  if (*a < Floor + 0x100000) return KERN_NO_SPACE;   // the app itself
  Live++; return KERN_SUCCESS;
}
static void mach_vm_deallocate(int, mach_vm_address_t, mach_vm_size_t) { Live--; }
namespace LogMan::Msg { template<typename... A> void EFmt(A&&...) {} }
static int Aliases;
@FEX@
typedef void (*ios_alias_cb_t)(unsigned long long, unsigned long long, unsigned long long);
static void ToFex(unsigned long long a, unsigned long long b, unsigned long long c) { BTCpu64IosAddAliasMapping(a, b, c); }
static int ios_alias_per_process_enabled() { return 1; }
static ios_alias_cb_t ios_alias_cb_for(void*) { return ToFex; }
static ios_alias_cb_t ios_jit_alias_pushback_cb;
static void* ios_jit_alias_pushback_peb;
void ios_push_subfloor_window( unsigned long long low_base, unsigned long long real_base, unsigned long long size, void *owner );
@NTDLL@
int main(int argc, char**) {
  int peb = 0, other = 0;
  const uint64_t Base = 0x100000000, Real = 0x7200000000, Size = 0x10000;
  ios_register_subfloor_image(0x400000, 0x5000, 0x7100000000, &peb);       // below 4 GB: always
  assert(ios_subfloor_translate(0x401234, &peb) == 0x7100001234 && IosSubfloorToReal(0x401234) == 0x7100001234);
  ios_register_subfloor_image(Base, Size, Real, &peb);
  if (argc > 1) {                                                          // MADEIRA_SUBFLOOR_HIGH=0
    assert(!ios_subfloor_translate(Base + 0x10, &peb) && IosSubfloorToReal(Base + 0x10) == Base + 0x10);
    return 0;
  }
  assert(ios_subfloor_translate(Base + Size - 1, &peb) == Real + Size - 1);
  assert(!ios_subfloor_translate(Base + Size, &peb) && !ios_subfloor_translate(Base, &other));
  assert(IosSubfloorToReal(Base + Size - 1) == Real + Size - 1 && IosSubfloorToReal(Base + Size) == Base + Size);
  assert(IosSubfloorToLow(Real + 0x20) == Base + 0x20);
  assert(!ios_subfloor_high_ok(Floor - 0x4000, 0x8000));                   // its end is inside the address space
  assert(!ios_subfloor_high_ok(Floor, 0x4000) && !ios_subfloor_high_ok(0x140000000, 0x4000) && !ios_subfloor_high_ok(0x200000000, 0x4000));
  assert(!Aliases && !Live);                                               // no JIT alias, no page left allocated
  BTCpu64IosAddAliasMapping(0x7200000000, 0x7300000000, 0x1000);
  assert(Aliases == 1);
}
'''
with tempfile.TemporaryDirectory() as directory:
    cpp, exe = Path(directory, "t.cpp"), Path(directory, "t")
    cpp.write_text(HARNESS.replace("@FEX@", table).replace("@NTDLL@", ntdll))
    subprocess.run(["c++", "-std=c++20", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-w", str(cpp), "-o", str(exe)],
                   check=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("MADEIRA_")}
    subprocess.run([str(exe)], env=env, check=True)
    subprocess.run([str(exe), "off"], env=dict(env, MADEIRA_SUBFLOOR_HIGH="0"), check=True)
print("PASS: a window between 4 GB and the floor reaches ntdll's fault path and FEX; =0 keeps the 4 GB limit")
