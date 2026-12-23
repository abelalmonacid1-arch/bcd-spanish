#!/usr/bin/env python3
"""[win-create] / [tiny-win] and env.MADEIRA_TINY_WINDOW_FIX (build 578); no Wine runs.

American Truck Simulator (Steam 270880, iPad16,10, build 576) opens as a 132x38 window -- Wine's minimum
window size -- whose swapchain draws 1024x768, and nothing ever sizes it. build/win32u-unix/driver_ios.c
now logs what each top-level window was asked for ([win-create]) and, for a swapchain window that stays
under 160x120 while a 320x200 or larger picture is drawn into it for 3 s, says so ([tiny-win]); with
env.MADEIRA_TINY_WINDOW_FIX = 1 it also sizes that window to the virtual screen (twice at most).
"""
from pathlib import Path
import os, subprocess, tempfile

root = Path(__file__).resolve().parents[2]
drv = (root / "build/win32u-unix/driver_ios.c").read_text()

# --- the decision region, compiled and run ---------------------------------------------------------------
region = drv[drv.index("/* tiny-test:begin"):drv.index("/* tiny-test:end */")]
harness = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
""" + region + r"""
int main( int argc, char **argv )
{
    int i;
    printf( "%d\n", ios_tiny_fix_enabled() );
    for (i = 1; i + 3 < argc; i += 4)
        printf( "%d\n", ios_tiny_window_is_tiny( atoi( argv[i] ), atoi( argv[i + 1] ), atoi( argv[i + 2] ), atoi( argv[i + 3] ) ) );
    return 0;
}
"""
# (client w, client h, drawable w, drawable h) -> tiny?
cases = [
    (132, 38, 1024, 768, 1),    # American Truck Simulator, build 576: 132x38 client of a popup, 1024x768 drawable
    (122, 2, 1440, 900, 1),     # the same window while it still had its caption (client 122x2, first drawable 1440x900)
    (126, 6, 1408, 648, 1),     # Dying Light's window (client 126x6) with the picture its video settings name
    (159, 119, 320, 200, 1),    # the edges: one pixel under the client limits, exactly the drawable minimum
    (160, 38, 1024, 768, 0),    # 160 wide is not tiny
    (132, 120, 1024, 768, 0),   # 120 high is not tiny
    (132, 38, 319, 768, 0),     # a drawable under 320 wide: nothing a game means to show larger
    (132, 38, 1024, 199, 0),    # a drawable under 200 high
    (132, 38, 132, 38, 0),      # a small window with a small picture is a small window, not a failure
    (1024, 768, 1024, 768, 0),  # every window of a game that works
    (1408, 648, 1408, 648, 0),
    (0, 0, 1024, 768, 1),       # a zero client area under a big picture is as tiny as it gets
]
with tempfile.TemporaryDirectory() as t:
    c = Path(t) / "tiny.c"
    c.write_text(harness)
    exe = Path(t) / "tiny"
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wno-unused-function", "-fsanitize=address,undefined",
                    str(c), "-o", str(exe)], check=True)

    def run(env, args):
        e = {k: v for k, v in os.environ.items() if k != "MADEIRA_TINY_WINDOW_FIX"}
        e.update(env)
        r = subprocess.run([str(exe)] + [str(a) for a in args], capture_output=True, text=True, env=e)
        assert r.returncode == 0, (env, r.returncode, r.stdout, r.stderr)
        return r.stdout.split()

    flat = [v for case in cases for v in case[:4]]
    out = run({}, flat)
    assert out[0] == "0", out                                   # unset: the switch is off
    assert [int(v) for v in out[1:]] == [case[4] for case in cases], (out, cases)
    for value, want in (("1", "1"), ("0", "0"), ("", "0"), ("2", "0"), ("11", "0"), ("true", "0"), ("on", "0")):
        assert run({"MADEIRA_TINY_WINDOW_FIX": value}, [])[0] == want, (value, want)   # exactly "1" turns it on

print("PASS: a swapchain window under 160x120 with a 320x200 or larger picture is the failing signature (Truck Simulator, "
      "Dying Light, the edges, working games and small-with-small untouched); only an exact 1 turns the resize on")
