#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A Direct3D 9 query that never completes (round 624, agent D2 S18; Counter-Strike: Source W69RYK).

Counter-Strike: Source's render thread polled MTLD3D9Query::GetData 13.8 million times a second for good and no line said which query
or in which state. DXMT's D3D9 frontend has the opt-in watchdog DXMT_D9_QUERY_LOST_MS (an occlusion query whose work retired that many
ms ago without its result is answered as visible, until the next Issue(END)). Its decision, madeira_d9_query_lost, is cut from
d3d9_query.cpp, compiled on the host and run.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
src = pathlib.Path(os.environ.get("DXMT_SRC_DIR", R / "dxmt")) / "src"
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1800]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


if not (src / "d3d9" / "d3d9_query.cpp").is_file():
    print(f"FAIL: d3d9 stuck queries: no dxmt sources at {src} (check out the submodule or set DXMT_SRC_DIR)")
    sys.exit(1)

with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    cpp = (src / "d3d9" / "d3d9_query.cpp").read_text()
    fn = cpp[cpp.index("/* d9-query-lost-test:begin */"):cpp.index("/* d9-query-lost-test:end */")]
    harness = r'''
#include <cstdint>
#include <cstdio>
@FN@
int main() {
  const uint64_t ms = 1000000ull, t0 = 5000 * ms;
  /* ended, event_seq, coherent_seq, issue_ns, now_ns, limit_ms */
  printf("behind=%d\n", madeira_d9_query_lost(true, 7021, 7020, t0, t0 + 5000 * ms, 2000));     /* the GPU has not reached it */
  printf("early=%d\n", madeira_d9_query_lost(true, 7021, 7023, t0, t0 + 1999 * ms, 2000));      /* retired, 1.999 s */
  printf("due=%d\n", madeira_d9_query_lost(true, 7021, 7021, t0, t0 + 2000 * ms, 2000));        /* retired, 2 s */
  printf("off=%d\n", madeira_d9_query_lost(true, 7021, 7030, t0, t0 + 60000 * ms, 0));          /* the key off */
  printf("building=%d\n", madeira_d9_query_lost(false, 7021, 7030, t0, t0 + 60000 * ms, 2000)); /* never ended */
  printf("noseq=%d\n", madeira_d9_query_lost(true, 0, 7030, t0, t0 + 60000 * ms, 2000));        /* no END seq */
  printf("noissue=%d\n", madeira_d9_query_lost(true, 7021, 7030, 0, t0 + 60000 * ms, 2000));    /* completed (issue time cleared) */
  printf("back=%d\n", madeira_d9_query_lost(true, 7021, 7030, t0, t0 - ms, 2000));              /* a clock that went back */
  return 0;
}
'''
    cxx = shutil.which("c++") or shutil.which("clang++")
    (t / "h.cpp").write_text(harness.replace("@FN@", fn))
    b = subprocess.run([cxx, "-std=c++20", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-o", str(t / "h"), str(t / "h.cpp")],
                       capture_output=True, text=True)
    check("the watchdog's decision compiles on the host (C++20, -Werror)", b.returncode == 0, b.stderr[-1500:])
    if b.returncode == 0:
        got = dict(l.split("=") for l in subprocess.run([str(t / "h")], capture_output=True, text=True).stdout.split())
        check("decided only when the query ended, its work retired and the time passed; never with the key off, before END, after completion "
              "or when the clock went back",
              got == {"behind": "0", "early": "0", "due": "1", "off": "0", "building": "0", "noseq": "0", "noissue": "0", "back": "0"}, got)

print("PASS: d3d9 stuck queries" if ok else "FAIL: d3d9 stuck queries")
sys.exit(0 if ok else 1)
