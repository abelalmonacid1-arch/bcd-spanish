#!/usr/bin/env python3
# Copyright 2026 intraducine. This file was taken from https://github.com/willfaust/Madeira (branch playport/kosmickrisp, commit 07471e3)
# under GPL-3.0-or-later. See THIRD-PARTY-NOTICES.md.
# Modified by BCD 2026-12-16 to cover the build runner’s explicit Ninja job limit.
"""Exercise KosmicKrisp's real build routing (build/mesa-ios/build-kosmickrisp.sh) with stub compilers.

The source is the tree KK_MESA_SRC names, built as it is (no patch is applied); without KK_MESA_SRC the script refuses.
KK_SHADER_CACHE sets Mesa's shader cache option (disabled when unset), JOBS is passed to ninja as -j, and the library lands in
KK_OUT (default $KK_WORK/out). build-kosmickrisp-bcd.sh, the driver the make step runs, passes the pinned worktree
build/src/mesa-kosmickrisp (tools/src.sh) and turns the shader cache on.
"""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "build/mesa-ios/build-kosmickrisp.sh"

bcd = (ROOT / "build/mesa-ios/build-kosmickrisp-bcd.sh").read_text()
assert 'SRC="$("$R/tools/src.sh" mesa-kosmickrisp)"' in bcd and 'export KK_MESA_SRC="$SRC"' in bcd
assert 'export KK_SHADER_CACHE="${KK_SHADER_CACHE:-enabled}"' in bcd
assert bcd.index('export KK_MESA_SRC="$SRC"') < bcd.index('bash "$HERE/build-kosmickrisp.sh"')

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    tools = root / "bin"
    tools.mkdir()
    log = root / "commands"
    for command, script in {
        "patch": 'echo "patch:$*" >> "$TEST_LOG"',
        "xcrun": 'echo /mock-sdk',
        "meson": 'echo "meson:$*" >> "$TEST_LOG"; mkdir -p "$2"; touch "$2/build.ninja"',
        "ninja": (
            'if [ -n "${JOBS:-}" ]; then [ "$1" = -j ] && [ "$2" = "$JOBS" ] || exit 2; shift 2; fi\n'
            '[ "$#" = 3 ] && [ "$1" = -C ] && [ -f "$2/build.ninja" ] || exit 3\n'
            '[ "$3" = src/kosmickrisp/vulkan/libvulkan_kosmickrisp.dylib ] || exit 4\n'
            'mkdir -p "$2/src/kosmickrisp/vulkan"; touch "$2/$3"'
        ),
        "install_name_tool": 'exit 0',
    }.items():
        path = tools / command
        path.write_text("#!/bin/sh\nset -eu\n" + script + "\n")
        path.chmod(0o755)

    def env_for(work, source, cache, jobs):
        env = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"], KK_WORK=str(work), TEST_LOG=str(log))
        for key in ["KK_MESA_SRC", "KK_SHADER_CACHE", "KK_OUT", "JOBS"]:
            env.pop(key, None)
        if source:
            env["KK_MESA_SRC"] = str(source)
        if cache:
            env["KK_SHADER_CACHE"] = cache
        if jobs:
            env["JOBS"] = jobs
        return env

    missing = subprocess.run(["bash", str(SCRIPT)], env=env_for(root / "none", None, None, ""), capture_output=True, text=True)
    assert missing.returncode and "KK_MESA_SRC" in missing.stderr, missing.stderr

    for cache, jobs in [(c, n) for c in (None, "enabled") for n in ("", "4")]:
        work = root / ("work-" + (cache or "default") + jobs)
        source = root / ("src-" + (cache or "default") + jobs)
        (source / "src/kosmickrisp").mkdir(parents=True)
        (source / "src/kosmickrisp/meson.build").touch()
        clc = work / "host-tools/bin/kk_clc"
        clc.parent.mkdir(parents=True)
        clc.write_text("#!/bin/sh\nexit 0\n")
        clc.chmod(0o755)
        log.write_text("")
        subprocess.run(["bash", str(SCRIPT)], env=env_for(work, source, cache, jobs), check=True, capture_output=True)
        recorded = log.read_text()
        assert "meson:setup " + str(work / "build-ios") + " " + str(source) + " " in recorded, recorded
        assert "-Dshader-cache=" + (cache or "disabled") in recorded, recorded
        assert "patch:" not in recorded, recorded
        assert (work / "out/libvulkan_kosmickrisp.dylib").exists()
print("PASS: KosmicKrisp build routing: the KK_MESA_SRC tree built unpatched, shader cache on and off, with and without explicit jobs; the BCD driver passes the pinned worktree")
