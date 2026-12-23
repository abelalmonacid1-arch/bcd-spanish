#!/usr/bin/env python3
"""WoW64 thread contexts on the server side (build/wineserver/mach_ios.c); no Wine runs."""
from pathlib import Path
import re, subprocess, tempfile

root = Path(__file__).resolve().parents[2]
src = (root / "build/wineserver/mach_ios.c").read_text()


offs = dict(re.findall(r"#define (IOS_X86_\w+)\s+(0x[0-9a-f]+)\b", src))
fields = ["FLAGS", "DR0", "FLOAT", "CR0NPX", "SEGGS", "SEGFS", "SEGES", "SEGDS", "EDI", "ESI", "EBX", "EDX",
          "ECX", "EAX", "EBP", "EIP", "SEGCS", "EFLAGS", "ESP", "SEGSS", "EXT", "CTXLEN"]
harness = r"""
#include <stddef.h>
#include <stdint.h>
typedef uint32_t DWORD; typedef uint8_t BYTE;
typedef struct { DWORD ControlWord, StatusWord, TagWord, ErrorOffset, ErrorSelector, DataOffset, DataSelector;
                 BYTE RegisterArea[80]; DWORD Cr0NpxState; } FLOATING_SAVE_AREA;
typedef struct { DWORD ContextFlags, Dr0, Dr1, Dr2, Dr3, Dr6, Dr7; FLOATING_SAVE_AREA FloatSave;
                 DWORD SegGs, SegFs, SegEs, SegDs, Edi, Esi, Ebx, Edx, Ecx, Eax, Ebp, Eip, SegCs, EFlags, Esp, SegSs;
                 BYTE ExtendedRegisters[512]; } I386_CONTEXT;
"""
names = {"FLAGS": "ContextFlags", "DR0": "Dr0", "FLOAT": "FloatSave", "CR0NPX": "FloatSave.Cr0NpxState",
         "SEGGS": "SegGs", "SEGFS": "SegFs", "SEGES": "SegEs", "SEGDS": "SegDs", "EDI": "Edi", "ESI": "Esi",
         "EBX": "Ebx", "EDX": "Edx", "ECX": "Ecx", "EAX": "Eax", "EBP": "Ebp", "EIP": "Eip", "SEGCS": "SegCs",
         "EFLAGS": "EFlags", "ESP": "Esp", "SEGSS": "SegSs", "EXT": "ExtendedRegisters"}
for f in fields:
    v = offs["IOS_X86_" + f]
    if f == "CTXLEN":
        harness += f"_Static_assert(sizeof(I386_CONTEXT) == {v}, \"{f}\");\n"
    else:
        harness += f"_Static_assert(offsetof(I386_CONTEXT, {names[f]}) == {v}, \"{f}\");\n"
harness += "int main(void) { return 0; }\n"
with tempfile.TemporaryDirectory() as t:
    c = Path(t) / "layout.c"; c.write_text(harness)
    subprocess.run(["cc", "-std=gnu11", "-Wall", str(c), "-o", str(Path(t) / "layout")], check=True)
print("PASS: I386_CONTEXT offsets match the winnt.h layout")

