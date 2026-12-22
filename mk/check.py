#!/usr/bin/env python3
"""Run the checks of mk/checks.txt: each "## <name>" block with bash -e from the repository root after mk/env.sh,
in parallel, after writing build/obj/build-definition.txt (see definition()). Logs go to build/logs/check/<n>.log; failures are listed at the end.

usage: mk/check.py [-j N] [NAME-SUBSTRING ...]   (only the checks whose name contains one of the substrings)
"""
import argparse
import concurrent.futures
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS = os.path.join(ROOT, "build", "logs", "check")


def checks():
    out, name, body = [], None, []
    for line in open(os.path.join(ROOT, "mk", "checks.txt")):
        if line.startswith("## "):
            if name:
                out.append((name, "".join(body)))
            name, body = line[3:].strip(), []
        elif name:
            body.append(line)
    if name:
        out.append((name, "".join(body)))
    return out


def definition():
    """build/obj/build-definition.txt: the whole build definition (Makefile, mk/*.sh, the steps, the scripts only
    the steps run, the checks) in one file, the text
    the checks read when they ask whether the build runs something."""
    parts = ["Makefile", "mk/env.sh"]
    parts += sorted("mk/" + f for f in os.listdir(os.path.join(ROOT, "mk")) if f.endswith(".sh") and f != "env.sh")
    parts += sorted("mk/steps/" + f for f in os.listdir(os.path.join(ROOT, "mk", "steps")) if f.endswith(".sh"))
    parts += ["build/verify-pe.sh", "build/vcruntime/fetch.sh", "build/wine-macos/config-ios.h"]
    parts.append("mk/checks.txt")
    os.makedirs(os.path.join(ROOT, "build", "obj"), exist_ok=True)
    with open(os.path.join(ROOT, "build", "obj", "build-definition.txt"), "w") as out:
        for p in parts:
            out.write("# == %s\n" % p)
            out.write(open(os.path.join(ROOT, p)).read())


def run(item):
    n, (name, body) = item
    t = time.time()
    with open(os.path.join(LOGS, "%03d.log" % n), "w") as log:
        log.write("## %s\n" % name)
        log.flush()
        try:
            rc = subprocess.run(["bash", "-e", "-c", 'source mk/env.sh && eval "$0"', body], cwd=ROOT,
                                stdout=log, stderr=subprocess.STDOUT, timeout=1800).returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    return n, name, rc, time.time() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-j", type=int, default=8)
    ap.add_argument("names", nargs="*")
    a = ap.parse_args()
    os.makedirs(LOGS, exist_ok=True)
    definition()
    todo = [(n, c) for n, c in enumerate(checks(), 1)
            if not a.names or any(s.lower() in c[0].lower() for s in a.names)]
    if not todo:
        sys.exit("no check matches " + " ".join(a.names))
    failed = []
    with concurrent.futures.ThreadPoolExecutor(a.j) as ex:
        for n, name, rc, dt in ex.map(run, todo):
            if rc != 0:
                failed.append((n, name, rc))
                print("FAIL %3d %s (rc %s, %ds): build/logs/check/%03d.log" % (n, name, rc, dt, n), flush=True)
    print("%d checks, %d failed" % (len(todo), len(failed)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
