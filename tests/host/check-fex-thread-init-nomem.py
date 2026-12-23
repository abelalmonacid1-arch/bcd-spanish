#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The WOW64 FEX module's log sampler for handled self-modifying code (build/src/fex-xtajit-wow64, Source/Windows/WOW64/Module.cpp).

The sampler, cut from the file and compiled on the host, prints the first 256 lines, which the Auto-Tune rule wow-rwx-plain-smc
counts, and then every 4096th.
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

once = module.read_text()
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
with tempfile.TemporaryDirectory(prefix="madeira-fex-smc-log-") as tmp:
    tree = Path(tmp)
    (tree / 'sample.cpp').write_text(code)
    b = subprocess.run(['c++', '-std=c++17', str(tree / 'sample.cpp'), '-o', str(tree / 'sample')], capture_output=True, text=True)
    check('the 256-line Auto-Tune threshold and bounded later sampling hold', b.returncode == 0 and
          subprocess.run([str(tree / 'sample')], capture_output=True).returncode == 0, b.stderr)

print("PASS: the SMC log sampler keeps the first 256 lines, then every 4096th" if ok else "FAILED: FEX SMC log sampler")
sys.exit(0 if ok else 1)
