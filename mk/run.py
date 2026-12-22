#!/usr/bin/env python3
"""Run the build steps in mk/steps in order, skipping a step whose key and outputs are unchanged.

A step is mk/steps/NNNN-<name>.sh, run by bash -e from the repository root after mk/env.sh. Its header comments say what
it depends on:

    # inputs: <input> ...      what the key is made of (several lines allowed)
    # outputs: <path> ...      files or directories it makes; their hashes are kept with the key
    # failure: warn            a failure is reported and the build goes on (default: stop)
    # resets: later            running it forgets every later step (it replaces what they made)
    # runs: always             it runs on every build (checks of what the earlier steps made)

Inputs:
    <path>         a file or directory of this repository: the content of every file in it
                   that git does not ignore
    sub:<path>     a submodule: its commit, and its local changes if any
    pin:<name>     a source of build/pins.txt: its commit
    env:<VAR>      an environment variable
    cmd:<command>  the output of a command (spaces as %20)

The step script itself and mk/env.sh are always inputs. The key and the output hashes are kept in
build/stamps/<name>. A step runs when its key changed, when an output is missing or differs from
what the step left, or when asked by name (--redo). --adopt takes what is in the tree as the steps' output: it writes
their stamps without running them.

usage: mk/run.py [--list] [--adopt] [--redo NAME,...] [--only NAME,...] [--from NAME] [--to NAME]
"""
import argparse
import hashlib
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = os.path.join(ROOT, "mk", "steps")
STAMPS = os.path.join(ROOT, "build", "stamps")
LOGS = os.path.join(ROOT, "build", "logs")


def steps():
    out = []
    for f in sorted(os.listdir(STEPS)):
        if not f.endswith(".sh"):
            continue
        name = f[:-3].split("-", 1)[1]
        meta = {"inputs": [], "outputs": [], "failure": "stop", "resets": "", "runs": ""}
        for line in open(os.path.join(STEPS, f)):
            if not line.startswith("#"):
                if line.strip() and not line.startswith("#!"):
                    break
                continue
            k, sep, v = line[1:].strip().partition(":")
            if sep and k in ("inputs", "outputs"):
                meta[k] += v.split()
            elif sep and k in ("failure", "resets", "runs"):
                meta[k] = v.strip()
        out.append((name, os.path.join(STEPS, f), meta))
    return out


def git(*args, cwd=ROOT):
    return subprocess.run(["git", *args], cwd=cwd, check=True, stdout=subprocess.PIPE, text=True).stdout


def files_of(path):
    full = os.path.join(ROOT, path)
    if os.path.isfile(full):
        return [path]
    if not os.path.isdir(full):
        return []
    listed = git("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", path).split("\0")
    return sorted(f for f in set(listed) if f and os.path.isfile(os.path.join(ROOT, f)))


def file_hash(path, h):
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)


def pin(name):
    for line in open(os.path.join(ROOT, "build", "pins.txt")):
        f = line.split()
        if f and not f[0].startswith("#") and f[0] == name:
            return f[2]
    raise SystemExit("no pin " + name)


def key(script, inputs):
    h = hashlib.sha256()
    for f in (script, os.path.join(ROOT, "mk", "env.sh")):
        h.update(f.encode() + b"\0")
        file_hash(f, h)
    for i in inputs:
        h.update(b"\1" + i.encode() + b"\0")
        kind, sep, arg = i.partition(":")
        if not sep:
            kind, arg = "path", i
        if kind == "path":
            for f in files_of(arg):
                h.update(f.encode() + b"\0")
                file_hash(os.path.join(ROOT, f), h)
        elif kind == "sub":
            d = os.path.join(ROOT, arg)
            h.update(git("rev-parse", "HEAD", cwd=d).encode())
            h.update(git("diff", "HEAD", "--no-ext-diff", "--ignore-submodules=dirty", cwd=d).encode())
        elif kind == "pin":
            h.update(pin(arg).encode())
        elif kind == "env":
            h.update(os.environ.get(arg, "").encode())
        elif kind == "cmd":
            r = subprocess.run(arg.replace("%20", " "), shell=True, cwd=ROOT, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT)
            h.update(r.stdout)
        else:
            raise SystemExit("unknown input " + i)
    return h.hexdigest()


def output_hashes(outputs):
    out = {}
    for o in outputs:
        full = os.path.join(ROOT, o)
        if os.path.isdir(full):
            h = hashlib.sha256()
            for d, dirs, fs in os.walk(full):
                dirs.sort()
                for f in sorted(fs):
                    p = os.path.join(d, f)
                    h.update(os.path.relpath(p, full).encode() + b"\0")
                    if os.path.islink(p):
                        h.update(os.readlink(p).encode())
                    elif os.path.isfile(p):
                        file_hash(p, h)
            out[o] = h.hexdigest()
        elif os.path.isfile(full):
            h = hashlib.sha256()
            file_hash(full, h)
            out[o] = h.hexdigest()
        else:
            out[o] = "missing"
    return out


def read_stamp(name):
    p = os.path.join(STAMPS, name)
    if not os.path.exists(p):
        return None, {}
    lines = open(p).read().splitlines()
    outs = {}
    for line in lines[1:]:
        h, _, o = line.partition(" ")
        outs[o] = h
    return lines[0], outs


def write_stamp(name, k, outs):
    os.makedirs(STAMPS, exist_ok=True)
    with open(os.path.join(STAMPS, name), "w") as f:
        f.write(k + "\n" + "".join("%s %s\n" % (h, o) for o, h in outs.items()))


def state(name, script, meta):
    k = key(script, meta["inputs"])
    old, outs = read_stamp(name)
    if old != k:
        return k, "changed" if old else "new"
    now = output_hashes(meta["outputs"])
    for o, h in now.items():
        if h == "missing":
            return k, "missing " + o
        if outs.get(o) != h:
            return k, "differs " + o
    return k, None


def run(name, script, meta, k):
    os.makedirs(LOGS, exist_ok=True)
    log = os.path.join(LOGS, name + ".log")
    t = time.time()
    print("== %s" % name, flush=True)
    with open(log, "w") as f:
        p = subprocess.Popen(["bash", "-e", "-c", 'source mk/env.sh && source "$0"', script], cwd=ROOT,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for line in p.stdout:
            f.buffer.write(line)
            if line.startswith((b"::error", b"::warning", b"::notice")):
                sys.stdout.buffer.write(b"   " + line)
                sys.stdout.flush()
        rc = p.wait()
    dt = time.time() - t
    if rc == 0:
        write_stamp(name, k, output_hashes(meta["outputs"]))
        print("   done in %ds" % dt, flush=True)
        return True
    os.makedirs(STAMPS, exist_ok=True)
    try:
        os.remove(os.path.join(STAMPS, name))
    except FileNotFoundError:
        pass
    tail = open(log, errors="replace").read().splitlines()[-30:]
    print("\n".join("   | " + l for l in tail))
    if meta["failure"] == "warn":
        print("   FAILED (rc %d, %ds), going on: %s" % (rc, dt, log), flush=True)
        return True
    print("   FAILED (rc %d, %ds): %s" % (rc, dt, log), flush=True)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--adopt", action="store_true")
    ap.add_argument("--redo", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--from", dest="start")
    ap.add_argument("--to")
    a = ap.parse_args()
    redo = set(filter(None, a.redo.split(",")))
    only = set(filter(None, a.only.split(",")))
    all_steps = steps()
    names = [s[0] for s in all_steps]
    for n in redo | only | {a.start, a.to} - {None}:
        if n not in names:
            raise SystemExit("no step " + n)
    on = a.start is None
    for name, script, meta in all_steps:
        on = on or name == a.start
        if not on or (only and name not in only):
            if name == a.to:
                break
            continue
        k, why = state(name, script, meta)
        if meta["runs"] == "always":
            why = "always"
        if name in redo:
            why = "asked"
        if a.list:
            print("%-28s %s" % (name, why or "up to date"))
        elif a.adopt:
            write_stamp(name, k, output_hashes(meta["outputs"]))
            print("%-28s adopted" % name)
        elif why:
            print("-- %s: %s" % (name, why), flush=True)
            if meta["resets"] == "later":
                for later in names[names.index(name) + 1:]:
                    try:
                        os.remove(os.path.join(STAMPS, later))
                    except FileNotFoundError:
                        pass
            if not run(name, script, meta, k):
                sys.exit(1)
        if name == a.to:
            break


if __name__ == "__main__":
    main()
