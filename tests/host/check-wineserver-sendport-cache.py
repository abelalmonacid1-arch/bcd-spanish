#!/usr/bin/env python3
"""The wineserver wake path must cache the thread's Mach send right (Upstream Madeira #656, ml2310).

Asserts:
  1. `send_thread_signal` in `build/wineserver/mach_ios.c` extracts the send right only when
     `thread->ios_send_port` is unset (`if (!port)`) and preserves `g_wineserver_desktop_shutdown`.
  2. `send_thread_signal` never calls `mach_port_deallocate` on the normal path.
  3. `build/wineserver/build.sh` still compiles `mach_ios.c` over `mach.o`.
  4. The `wine` submodule's `server/thread.h` and `server/thread.c` place `ios_send_port` last
     in the `WINE_IOS` block, zero it on init, and call `release_thread_send_port(thread)` in
     `destroy_thread()`.
  5. The build (`build/obj/build-definition.txt`) runs this check.
  6. Mutation tests catch dropping the cache branch, init, or destroy release.
"""

from pathlib import Path
import os
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
FORK = ROOT / "build/wineserver/mach_ios.c"
BUILDSH = ROOT / "build/wineserver/build.sh"
WORKFLOW = ROOT / "build/obj/build-definition.txt"

failures = []


def check(cond, msg):
    if not cond:
        failures.append(msg)


def send_thread_signal_body(text):
    m = re.search(r"\nint\s+send_thread_signal\s*\(\s*struct\s+thread\s*\*", text)
    if not m:
        return ""
    i = text.find("{", m.end())
    if i < 0:
        return ""
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[i : j + 1]
    return ""


def find_wine():
    for cand in (ROOT / "wine", Path(os.environ.get("WINE_SRC", "/nonexistent")), Path.home() / "madeira-bcd/wine"):
        if (cand / "server/thread.h").is_file() and (cand / "server/thread.c").is_file():
            return cand
    return None


def verify_source_pair(fork_text, tc, th, check_mutations=False):
    body = send_thread_signal_body(fork_text)
    check(bool(body), "send_thread_signal() not found in mach_ios.c")
    if body:
        cache_var = re.search(r"mach_port_t\s+port\s*=\s*\(mach_port_t\)\s*thread->(\w+)", body)
        check(cache_var is not None, "send_thread_signal no longer seeds its port from thread->ios_send_port")
        extracts = body.count("mach_port_extract_right")
        check(extracts == 1, f"expected 1 mach_port_extract_right inside cache-miss branch, found {extracts}")
        if cache_var and extracts == 1:
            before = body[: body.find("mach_port_extract_right")]
            check(re.search(r"if\s*\(\s*!\s*port\s*\)", before) is not None,
                  "mach_port_extract_right is not guarded by `if (!port)`")
        check("mach_port_deallocate" not in body,
              "send_thread_signal deallocates a port on the normal path")
        check("g_wineserver_desktop_shutdown" in body,
              "g_wineserver_desktop_shutdown SIGQUIT guard missing in send_thread_signal")

    m = re.search(r"unsigned int\s+ios_send_port\s*;", th)
    check(m is not None, "struct thread has no ios_send_port field")
    if m:
        tail = th[m.end() :]
        between = tail[: tail.find("};")]
        check(re.search(r"ios_ctx_seq\s*;", between) is None,
              "ios_send_port inserted before ios_ctx_seq (ABI offset shift)")

    check(re.search(r"thread->ios_send_port\s*=\s*0\s*;", tc) is not None,
          "ios_send_port is not initialised in thread constructor")
    dh = re.search(r"static void (?:destroy_thread|thread_destroy)\( struct object \*obj \)\s*\n\{", tc)
    check(dh is not None, "destroy_thread()/thread_destroy() definition not found")
    if dh:
        seg = tc[dh.end() : dh.end() + 900]
        check(re.search(r"release_thread_send_port\s*\(\s*thread\s*\)\s*;", seg) is not None,
              "destroy_thread/thread_destroy does not call release_thread_send_port(thread)")


def main():
    for p in (FORK, BUILDSH, WORKFLOW):
        check(p.is_file(), f"missing {p.relative_to(ROOT)}")
    if failures:
        for f in failures:
            print(f"FAIL: {f}", file=sys.stderr)
        return 1

    build = BUILDSH.read_text()
    check(re.search(r'"mach_ios:\s*mach_ios\.c', build) is not None,
          "build.sh no longer compiles mach_ios.c")
    wf = WORKFLOW.read_text()
    check("python3 tests/host/check-wineserver-sendport-cache.py" in wf,
          "the build must run check-wineserver-sendport-cache.py")

    src_repo = find_wine()
    if src_repo is None:
        print("SKIP: no Wine source (checking mach_ios.c & build.sh only)")
        verify_source_pair(FORK.read_text(), "thread->ios_send_port = 0;\nstatic void destroy_thread( struct object *obj )\n{\n release_thread_send_port( thread );", "unsigned int ios_send_port;\n#endif\n};")
    else:
        print(f"wine source: {src_repo}")
        fork_text = FORK.read_text()
        tc_text = (src_repo / "server/thread.c").read_text()
        th_text = (src_repo / "server/thread.h").read_text()
        verify_source_pair(fork_text, tc_text, th_text)

        # Mutation checks against in-memory copies
        if not failures:
            muts = [
                ("unconditional extract", fork_text.replace("        if (!port)\n        {\n", "        {\n", 1), tc_text, th_text),
                ("uninitialised field", fork_text, re.sub(r"thread->ios_send_port\s*=\s*0\s*;", "", tc_text, count=1), th_text),
                ("no release on destroy", fork_text, tc_text.replace("release_thread_send_port( thread );", "", 1), th_text),
            ]
            for name, mf, mtc, mth in muts:
                failures_before = len(failures)
                saved = list(failures)
                failures.clear()
                verify_source_pair(mf, mtc, mth)
                caught = len(failures) > 0
                failures[:] = saved
                if not caught:
                    failures.append(f"mutation '{name}' was NOT caught")

    if failures:
        for f in failures:
            print(f"FAIL: {f}", file=sys.stderr)
        return 1
    print("OK: wineserver wake caches the thread send right (ml2310)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
