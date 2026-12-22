#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A 32-bit thread without an emulator state ends alone (round 630, agent A2 S3).

The 32-bit Steam client on a 63 GB map (9PB1B5, W2J15H, R883EG) filled the emulator's window; FEXCore's CreateThread returned
NULL and BTCpuThreadInit read through it (libwow64fex.dll+0x102af4, fault-addr 0x0), which ended the whole client.

Checks on the WOW64 build's FEX (build/src/fex-xtajit-wow64, Source/Windows/WOW64/Module.cpp): the NULL test comes right after
CreateThread and before the first use of the state; the lock is a unique_lock on the same mutex and is released before
NtTerminateThread, which comes before the return; NtTerminateThread is declared at file scope before the function (FEX's winternl.h
lacks it); the ordinary SMC log sampler, cut from the file and compiled on the host, keeps the first 256 lines and then samples
every 4096th; CI runs this check.
"""
from pathlib import Path
import subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


module = root / "build/src/fex-xtajit-wow64/Source/Windows/WOW64/Module.cpp"
wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-fex-thread-init-nomem.py" in wf)

once = module.read_text()
fn = once[once.index("void BTCpuThreadInit() {"):]
fn = fn[:fn.index("\n}\n")]
create_call = "CreateThread()" if "auto* Thread = CTX->CreateThread();" in fn else "CreateThread(0, 0)"
create = fn.index("auto* Thread = CTX->" + create_call + ";")
test = fn.index("  if (!Thread) {")
first_use = fn.index("auto Frame = Thread->CurrentFrame;")
check("the NULL test is right after CreateThread, inside FEX_IOS_HOST, before the first use of the state",
      create < fn.index("#ifdef FEX_IOS_HOST") < test < fn.index("#endif") < first_use)
guard = fn[test:fn.index("#endif")]
check("the lock is a unique_lock on the creation mutex, released before NtTerminateThread, which comes before the return",
      "  std::unique_lock Lock(ThreadCreationMutex);" in fn and "std::scoped_lock" not in fn[:create]
      and guard.index("Lock.unlock();") < guard.index("NtTerminateThread(NtCurrentThread(), STATUS_NO_MEMORY);") < guard.index("return;")
      and "[wow64-tls] tid={:#x} CreateThread returned null" in guard)
check("NtTerminateThread is declared at file scope before the function",
      'extern "C" NTSTATUS WINAPI NtTerminateThread(HANDLE, LONG);' in once[:once.index("void BTCpuThreadInit() {")])

begin = once.index('static std::atomic<uint64_t> HandledSmcWrites')
end = once.index('\n          }', begin) + len('\n          }')
snippet = once[begin:end]
code = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
static unsigned printed;
struct LogMan { struct Msg { static void DFmt(const char *, unsigned, unsigned) { ++printed; } }; };
void step() {
    struct { unsigned Pc; } pc{1};
    auto *Context = &pc;
    unsigned FaultAddress = 2;
''' + snippet + r'''
}
int main() {
    for (int i = 1; i <= 131072; ++i) {
        step();
        if (i <= 256) assert(printed == static_cast<unsigned>(i));
        else assert(printed == 256u + static_cast<unsigned>(i / 4096));
    }
}
'''
with tempfile.TemporaryDirectory(prefix="madeira-fex-nomem-") as tmp:
    tree = Path(tmp)
    (tree / 'sample.cpp').write_text(code)
    b = subprocess.run(['c++', '-std=c++17', str(tree / 'sample.cpp'), '-o', str(tree / 'sample')], capture_output=True, text=True)
    check('the 256-line Auto-Tune threshold and bounded later sampling hold', b.returncode == 0 and
          subprocess.run([str(tree / 'sample')], capture_output=True).returncode == 0, b.stderr)

print("PASS: a 32-bit thread without an emulator state ends alone" if ok else "FAILED: FEX thread-init NULL guard")
sys.exit(0 if ok else 1)
