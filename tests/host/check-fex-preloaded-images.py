#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
"""The ARM64EC module records the images the loader mapped before its trackers existed.

Compiles that block of ProcessInit (build/src/fex-xtajit64, Source/Windows/ARM64EC/Module.cpp) against a loader list:
every image but the program, ntdll and the module itself is recorded once; MADEIRA_FEX_PRELOADED_IMAGES=0 records none.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = (ROOT / "build/src/fex-xtajit64/Source/Windows/ARM64EC/Module.cpp").read_text()
at = SOURCE.index('getenv("MADEIRA_FEX_PRELOADED_IMAGES")')
start = SOURCE.rindex("#ifdef FEX_IOS_HOST\n", 0, at) + len("#ifdef FEX_IOS_HOST\n")
BLOCK = SOURCE[start:SOURCE.index("\n#endif", at)]

HARNESS = r'''
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
struct LIST_ENTRY { LIST_ENTRY *Flink, *Blink; };
struct LDR_DATA_TABLE_ENTRY { LIST_ENTRY InLoadOrderLinks, InMemoryOrderLinks; void* DllBase; };
struct PEB_LDR_DATA { LIST_ENTRY InMemoryOrderModuleList; };
struct PEB { PEB_LDR_DATA* LdrData; };
struct __TEB { ::PEB* Peb; };
#define CONTAINING_RECORD(p, type, field) reinterpret_cast<const type*>(reinterpret_cast<const char*>(p) - offsetof(type, field))
static PEB_LDR_DATA Ldr;
static PEB Peb {&Ldr};
static __TEB Teb {&Peb};
static void* NtCurrentTeb() { return &Teb; }
static char __ImageBase;
namespace fextl { using string = std::string; }
namespace FEX::Windows {
static std::string GetSectionFilePath(uint64_t Base) { return "C:\\windows\\system32\\" + std::to_string(Base); }
static std::string_view BaseName(const std::string& Path) { return std::string_view(Path).substr(Path.rfind('\\') + 1); }
}
namespace LogMan::Msg { template<typename... A> void EFmt(A&&...) {} }
struct Tracker { std::vector<uint64_t> Bases; void HandleImageMap(std::string_view, uint64_t Base) { Bases.push_back(Base); } };
static Tracker T; static Tracker* InvalidationTracker = &T;
static uint64_t NtDllBase = 0x2000;

int main(int argc, char** argv) {
  void* MainModule = reinterpret_cast<void*>(0x1000);
  void* Bases[] = {MainModule, reinterpret_cast<void*>(0x2000), reinterpret_cast<void*>(0x3000), nullptr, &__ImageBase, reinterpret_cast<void*>(0x4000)};
  LDR_DATA_TABLE_ENTRY Entries[6] {};
  LIST_ENTRY* Prev = &Ldr.InMemoryOrderModuleList;
  for (int i = 0; i < 6; i++) { Entries[i].DllBase = Bases[i]; Prev->Flink = &Entries[i].InMemoryOrderLinks; Prev = Prev->Flink; }
  Prev->Flink = &Ldr.InMemoryOrderModuleList;
@BLOCK@
  if (argc > 1) assert(T.Bases.empty());
  else assert((T.Bases == std::vector<uint64_t> {0x3000, 0x4000}));
}
'''
with tempfile.TemporaryDirectory() as directory:
    cpp, exe = Path(directory, "t.cpp"), Path(directory, "t")
    cpp.write_text(HARNESS.replace("@BLOCK@", BLOCK))
    subprocess.run(["c++", "-std=c++20", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-Wno-invalid-offsetof",
                    str(cpp), "-o", str(exe)], check=True)
    env = {k: v for k, v in os.environ.items() if k != "MADEIRA_FEX_PRELOADED_IMAGES"}
    subprocess.run([str(exe)], env=env, check=True)
    subprocess.run([str(exe), "off"], env=dict(env, MADEIRA_FEX_PRELOADED_IMAGES="0"), check=True)
print("PASS: images already on the loader list are recorded, except the program, ntdll and the module; =0 records none")
