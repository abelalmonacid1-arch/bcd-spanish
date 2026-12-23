#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""driver_ios.c's winios_input_wake_enter / _leave mark a thread as a dialog thread and put its earlier mark back; no Wine runs.

The size/move loop of a game window needs the mark: its GetMessage waits without waking the driver in game mode, so the button-up would stay in
the app's input ring. A marked thread's wait (message_ios.c) wakes every 16 ms. MADEIRA_GAME_INPUT_WAKE=0 turns the marking off.
The two functions are cut out of driver_ios.c, compiled and run on the host.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
driver = (root / "build/win32u-unix/driver_ios.c").read_text()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)) if detail and not cond else ""))
    ok = ok and bool(cond)


enter = driver[driver.index("void winios_input_wake_enter( int *saved )"):]
enter = enter[:enter.index("void winios_input_wake_leave( int saved )")]
leave = driver[driver.index("void winios_input_wake_leave( int saved )"):]
leave = leave[:leave.index("\n}\n") + 3]
program = "#include <stdio.h>\n#include <stdlib.h>\nstatic __thread int winios_thread_shows_dialog;\n" + enter + leave + r'''
int main( int argc, char **argv )
{
    int saved, a, b;
    winios_thread_shows_dialog = atoi( argv[1] );
    winios_input_wake_enter( &saved );
    a = winios_thread_shows_dialog;
    winios_input_wake_leave( saved );
    b = winios_thread_shows_dialog;
    printf( "%d %d\n", a, b );
    return 0;
}
'''
tmp = Path(tempfile.mkdtemp(prefix="madeira-move-wake-"))
(tmp / "m.c").write_text(program)
r = subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Werror", "-o", str(tmp / "m"), str(tmp / "m.c")], capture_output=True, text=True)
check("the two functions compile on the host", r.returncode == 0, r.stderr)
if r.returncode == 0:
    def run(mark, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith("MADEIRA_")}
        e.update(env)
        return subprocess.run([str(tmp / "m"), str(mark)], capture_output=True, text=True, env=e).stdout.strip()
    check("an unmarked game thread is marked inside the loop and unmarked after it", run(0) == "1 0", run(0))
    check("a dialog thread stays marked after the loop", run(1) == "1 1", run(1))
    check("MADEIRA_GAME_INPUT_WAKE=0: nothing changes", run(0, MADEIRA_GAME_INPUT_WAKE="0") == "0 0", run(0, MADEIRA_GAME_INPUT_WAKE="0"))
print(("PASS" if ok else "FAIL") + ": the input wake mark is set and put back")
sys.exit(0 if ok else 1)
