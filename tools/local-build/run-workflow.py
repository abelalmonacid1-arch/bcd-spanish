#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Run .github/workflows/build-ipa.yml's build steps on this Mac.

Executes the job's run: steps in order, the way the GitHub runner would, and
stops before "Archive (unsigned)" (sign-install.sh does the signed build).

  uv run --script tools/local-build/run-workflow.py            # resume from the first step not done yet
  uv run --script tools/local-build/run-workflow.py --list     # list steps with their state
  uv run --script tools/local-build/run-workflow.py --from 42  # forget steps >= 42 and run from there
  uv run --script tools/local-build/run-workflow.py --checks   # also run the "Check ..." steps

Skipped: uses: steps (checkout, cache, artifact), "Select newest Xcode"
(sudo xcode-select; the current Xcode is used), "Check ..." steps unless
--checks, and everything from "Archive (unsigned)" on.
State: tools/local-build/state.json; logs: tools/local-build/logs/.
"""
import argparse, glob, json, os, re, subprocess, sys, tempfile, time
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
WF = os.path.join(ROOT, ".github/workflows/build-ipa.yml")
STATE = os.path.join(HERE, "state.json")
LOGS = os.path.join(HERE, "logs")
STOP_AT = "Archive (unsigned)"
SKIP_NAMES = {"Select newest Xcode"}
# Local differences from the GitHub runner (this Mac has more Homebrew formulae and a newer llvm).
#   shim_homebrew: /opt/homebrew/bin on PATH is replaced by a directory of symlinks to it, so CMake's
#                  find_package does not take /opt/homebrew as a prefix (Homebrew's fmt broke FEX's mingw builds).
#   env:           extra environment for the step.
#   prepend_path:  directories put in front of PATH for the step.
LOCAL_OVERRIDES = {
    "Build KosmicKrisp for iOS": {"env": {"KK_LLVM_CONFIG": "/opt/homebrew/opt/llvm@22/bin/llvm-config"}},
    # Homebrew's cmake searches /opt/homebrew itself and took Homebrew's fmt for FEX's mingw builds;
    # a pip cmake (tools/local-build/cmake-venv) does not.
    "Build xtajit64.dll (FEX 2612.1, Wine 12 AVX state, ReadFile RWX)": {"prepend_path": [os.path.join(HERE, "cmake-venv", "bin")], "shim_homebrew": True},
    "Build xtajit.dll (WOW64, FEX 2612.1 + Wine 12 arena handover)": {"prepend_path": [os.path.join(HERE, "cmake-venv", "bin")], "shim_homebrew": True},
    # DXC checks its generated headers against clang-format's output; Homebrew's llvm 23 formats differently.
    "Build dxcompiler.dll and ship it as dxcompiler-optin.dll": {"prepend_path": ["/opt/homebrew/opt/llvm@22/bin"]},
}
SHIM = os.path.join(HERE, "shim", "bin")


def homebrew_shim():
    os.makedirs(SHIM, exist_ok=True)
    for n in os.listdir("/opt/homebrew/bin"):
        dst = os.path.join(SHIM, n)
        if not os.path.lexists(dst):
            os.symlink(os.path.join("/opt/homebrew/bin", n), dst)
    return SHIM
OPEN = "${{"


def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE))
    return {"done": {}, "outcome": {}, "outputs": {}, "env": {}, "path": []}


def save_state(st):
    json.dump(st, open(STATE, "w"), indent=1)


def build_number():
    for line in open(os.path.join(ROOT, "docs/local-build/BUILD-NUMBER")):
        line = line.strip()
        if line and not line.startswith("#"):
            return line
    return "0"


def git_sha():
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def hash_files(args):
    hit = False
    for pat in re.findall(r"'([^']*)'", args):
        if glob.glob(os.path.join(ROOT, pat)):
            hit = True
    return "local" if hit else ""


def subst(text, st, extra_env):
    def repl(m):
        e = m.group(1).strip()
        if e == "github.run_number":
            return build_number()
        if e == "github.workspace":
            return ROOT
        if e.startswith("secrets."):
            return ""
        m2 = re.fullmatch(r"steps\.([\w-]+)\.outputs\.([\w-]+)", e)
        if m2:
            return st["outputs"].get(m2.group(1), {}).get(m2.group(2), "")
        m2 = re.fullmatch(r"env\.(\w+)", e)
        if m2:
            return extra_env.get(m2.group(1), "")
        m2 = re.fullmatch(r"hashFiles\((.*)\)", e)
        if m2:
            return hash_files(m2.group(1))
        raise SystemExit("unknown expression: " + e)
    return re.sub(r"\$\{\{(.*?)\}\}", repl, text)


def eval_if(cond, st, env, failed):
    c = cond.strip()
    if c.startswith(OPEN) and c.endswith("}}"):
        c = c[3:-2]
    c = re.sub(r"hashFiles\(([^)]*)\)", lambda m: repr(hash_files(m.group(1))), c)
    c = re.sub(r"steps\.([\w-]+)\.outputs\.cache-hit", "''", c)
    c = re.sub(r"steps\.([\w-]+)\.outputs\.([\w-]+)",
               lambda m: repr(st["outputs"].get(m.group(1), {}).get(m.group(2), "")), c)
    c = re.sub(r"steps\.([\w-]+)\.outcome", lambda m: repr(st["outcome"].get(m.group(1), "skipped")), c)
    c = re.sub(r"env\.(\w+)", lambda m: repr(env.get(m.group(1), "")), c)
    c = c.replace("always()", "True").replace("failure()", repr(failed)).replace("success()", repr(not failed))
    c = c.replace("&&", " and ").replace("||", " or ")
    c = re.sub(r"!(?!=)", " not ", c)
    return bool(eval(c, {}, {}))


def read_kv(path):
    out = {}
    if not os.path.exists(path):
        return out
    lines = open(path).read().split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^([\w-]+)<<(.+)$", line)
        if m:
            key, delim, val = m.group(1), m.group(2), []
            i += 1
            while i < len(lines) and lines[i] != delim:
                val.append(lines[i]); i += 1
            out[key] = "\n".join(val)
        elif "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
        i += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--from", dest="start", type=int)
    ap.add_argument("--checks", action="store_true")
    ap.add_argument("--redo", help="forget these steps (e.g. 280-285,455) so they run again")
    args = ap.parse_args()

    steps = yaml.safe_load(open(WF))["jobs"]["build"]["steps"]
    st = load_state()
    if args.start is not None:
        for k in list(st["done"]):
            if int(k) >= args.start:
                del st["done"][k]
        save_state(st)

    if args.redo:
        for part in args.redo.split(","):
            a, _, b = part.partition("-")
            for k in range(int(a), int(b or a) + 1):
                st["done"].pop(str(k), None)
        save_state(st)

    os.makedirs(LOGS, exist_ok=True)
    failed = False
    for i, s in enumerate(steps):
        name = str(s.get("name", s.get("uses", "?")))
        if name == STOP_AT:
            print("[%03d] stop before %s" % (i, name))
            if not args.list:
                print("workflow build steps done; next: tools/local-build/sign-install.sh")
            return
        skip = None
        if "uses" in s: skip = "uses"
        elif name in SKIP_NAMES: skip = "skip-local"
        elif name.startswith("Check") and not args.checks: skip = "check"
        if args.list:
            print("[%03d] %-10s %s" % (i, skip or st["done"].get(str(i), "-"), name)); continue
        if skip or str(i) in st["done"]:
            continue

        env = dict(os.environ)
        env.update(st["env"])
        env["PATH"] = ":".join(list(reversed(st["path"])) + [env.get("PATH", "")])
        if "if" in s and not eval_if(str(s["if"]), st, env, failed):
            print("[%03d] if false: %s" % (i, name))
            st["done"][str(i)] = "if-false"; save_state(st); continue

        tmp = tempfile.mkdtemp(prefix="wf-")
        files = {k: os.path.join(tmp, k) for k in ("env", "path", "output", "summary")}
        for f in files.values(): open(f, "w").close()
        env.update({
            "GITHUB_WORKSPACE": ROOT, "GITHUB_SHA": git_sha(), "GITHUB_REPOSITORY": "ssig33/bcd-games",
            "GITHUB_ENV": files["env"], "GITHUB_PATH": files["path"], "GITHUB_OUTPUT": files["output"],
            "GITHUB_STEP_SUMMARY": files["summary"], "RUNNER_TEMP": tmp, "RUNNER_OS": "macOS",
            "CI": "true", "GITHUB_ACTIONS": "true",
        })
        for k, v in (s.get("env") or {}).items():
            env[k] = subst(str(v), st, env)
        ov = LOCAL_OVERRIDES.get(name, {})
        env.update(ov.get("env", {}))
        if ov.get("prepend_path"):
            env["PATH"] = ":".join(ov["prepend_path"] + [env["PATH"]])
        if ov.get("shim_homebrew"):
            shim = homebrew_shim()
            parts = [shim if p == "/opt/homebrew/bin" else p for p in env["PATH"].split(":") if p != "/opt/homebrew/sbin"]
            env["PATH"] = ":".join(dict.fromkeys(parts))
        script = subst(s["run"], st, env)
        sp = os.path.join(tmp, "step.sh")
        open(sp, "w").write(script)
        shell = s.get("shell")
        if shell not in (None, "bash"):
            raise SystemExit("unsupported shell %r in step %d" % (shell, i))
        cmd = ["bash", "--noprofile", "--norc", "-eo", "pipefail", sp] if shell == "bash" else ["bash", "-e", sp]

        log = os.path.join(LOGS, "%03d-%s.log" % (i, re.sub(r"[^\w.-]+", "_", name)[:60]))
        print("[%03d] run: %s" % (i, name), flush=True)
        t0 = time.time()
        with open(log, "w") as lf:
            rc = subprocess.run(cmd, cwd=os.path.join(ROOT, s.get("working-directory", ".")), env=env,
                                stdout=lf, stderr=subprocess.STDOUT).returncode
        dt = time.time() - t0
        for line in open(log, errors="replace"):
            if line.startswith(("::error", "::warning")):
                print("      " + line.rstrip()[:300])

        st["env"].update(read_kv(files["env"]))
        st["path"] += [p for p in open(files["path"]).read().split("\n") if p]
        if s.get("id"):
            st["outputs"][s["id"]] = read_kv(files["output"])
        outcome = "success" if rc == 0 else "failure"
        if s.get("id"):
            st["outcome"][s["id"]] = outcome
        if rc != 0 and not s.get("continue-on-error"):
            print("[%03d] FAILED rc=%d (%.0fs), log: %s" % (i, rc, dt, log))
            save_state(st); sys.exit(1)
        print("[%03d] %s rc=%d (%.0fs)" % (i, outcome, rc, dt), flush=True)
        st["done"][str(i)] = outcome; save_state(st)


if __name__ == "__main__":
    main()
