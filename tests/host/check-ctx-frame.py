#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""MADEIRA_CTX_FRAME (build/wineserver/mach_ios.c): a thread parked in a syscall reports its saved frame unless it is 0; no Wine runs.

The production switch is cut from the source, compiled and run. It is read at each capture, so a later session's own line counts.
"""
from pathlib import Path
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[2] / "build/wineserver/mach_ios.c").read_text()
start = src.index("static int ios_ctx_frame_enabled(void)\n{")
switch = src[start:src.index("\n}\n", start) + 3]
harness = r"""
#include <stdio.h>
#include <stdlib.h>
""" + switch + r"""
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); return 1; } } while (0)
int main(void)
{
    unsetenv("MADEIRA_CTX_FRAME"); CHECK(ios_ctx_frame_enabled());
    setenv("MADEIRA_CTX_FRAME", "0", 1); CHECK(!ios_ctx_frame_enabled());
    setenv("MADEIRA_CTX_FRAME", "1", 1); CHECK(ios_ctx_frame_enabled());
    setenv("MADEIRA_CTX_FRAME", "0", 1); CHECK(!ios_ctx_frame_enabled());
    unsetenv("MADEIRA_CTX_FRAME"); CHECK(ios_ctx_frame_enabled());
    return 0;
}
"""
with tempfile.TemporaryDirectory() as t:
    c = Path(t) / "switch.c"
    c.write_text(harness)
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", str(c), "-o", str(Path(t) / "switch")], check=True)
    run = subprocess.run([str(Path(t) / "switch")], capture_output=True, text=True)
    print(run.stdout, end="")
    run.check_returncode()
print("PASS: MADEIRA_CTX_FRAME unset or 1 reports the saved frame, 0 the registers being executed")
