#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""A Steam game's Launch arguments (2026-11-20, a Discord request: Steam launch options such as -dx9, -windowed, -vulkan).

Checks:
  - CI runs this check; the app keeps the report field launch-user-args-length;
  - the app: MadeiraDock.configure sets MADEIRA_STEAM_HOST_ARGUMENTS from the game's Launch arguments and removes it when there are none
    (the host then passes "" as before), ContentView's Dock start hands the entry's arguments over, a Steam game started as "The game"
    gets Steam's arguments followed by the entry's, and the game page offers Launch arguments for Steam games;
  - Dock source (madeira-dock/src/launch.c): the host reads the variable once after the launch option and passes it to both LaunchApp
    calls; the host compiles with build.sh's flags where llvm-mingw is at hand.
"""
from pathlib import Path
import shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


wf = (root / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-dock-user-args.py\n" in wf)
dk = (root / "app/Madeira/MadeiraDock.swift").read_text()
allowed = dk[dk.index("static let reportAllowed: Set<String> = ["):]
allowed = allowed[:allowed.index("]")]
check("the app keeps the report field launch-user-args-length", '"launch-user-args-length"' in allowed)
check("MadeiraDock.configure sets MADEIRA_STEAM_HOST_ARGUMENTS from the arguments, and removes it when there are none",
      'static func configure(_ game: DockGame, launchOption: UInt32 = 0, arguments: String = "") {' in dk
      and 'if userArguments.isEmpty { unsetenv("MADEIRA_STEAM_HOST_ARGUMENTS") } else { setenv("MADEIRA_STEAM_HOST_ARGUMENTS", userArguments, 1) }' in dk)
cv = (root / "app/Madeira/ContentView.swift").read_text()
check("the Dock start hands the entry's Launch arguments over",
      'MadeiraDock.configure(game, launchOption: launchOption, arguments: profile?.arguments ?? "")' in cv)
lib = (root / "app/Madeira/Library.swift").read_text()
check("\"The game\": Steam's arguments for the program, then the entry's",
      'return [steamProgramArguments ?? "", arguments].map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }.joined(separator: " ")' in lib
      and "guard startsSteamGameDirectly else { return arguments }" in lib)
page = (root / "app/Madeira/BCDGamePageLive.swift").read_text()
check("the game page offers Launch arguments for Steam games too (not for the Wine desktop)",
      "if entry.desktop != true {\n" in page and "entry.desktop != true && entry.steamAppID == nil" not in page
      and "Steam hands them to the game when it starts it, like Steam's own Launch Options." in page)

READ = '    o->event("launch-option-index", (int32_t)launch_option);\n'
CALL_OLD = "((launch_fn)(*(void ***)manager)[2])(manager, &gameid, launch_option, 0, \"\");"
CALL_NEW = "((launch_fn)(*(void ***)manager)[2])(manager, &gameid, launch_option, 0, user_args);"
dock = root / "madeira-dock"
once = (dock / "src/launch.c").read_text()
check("the host reads the variable once after the launch option and passes it to both LaunchApp calls",
      once.count('GetEnvironmentVariableA("MADEIRA_STEAM_HOST_ARGUMENTS"') == 1 and once.count(CALL_NEW) == 2 and CALL_OLD not in once
      and once.index(READ) < once.index("static char user_args[4096];") < once.index(CALL_NEW))
check("a text longer than the buffer is dropped and reported as -1, a shorter one reports its length",
      'if (args_length >= sizeof(user_args)) { user_args[0] = 0; o->event("launch-user-args-length", -1); }' in once
      and 'else if (args_length) o->event("launch-user-args-length", (int32_t)args_length);' in once)
mingw = next((m for m in (root / "toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin",
                          Path.home() / "madeira-bcd/toolchains/llvm-mingw-20260421-ucrt-macos-universal/bin")
              if (m / "x86_64-w64-mingw32-clang").exists()), None)
if mingw:
    with tempfile.TemporaryDirectory(prefix="bcd-dock-args-") as t:
        t = Path(t)
        shutil.copytree(dock / "src", t / "src")
        b = subprocess.run([str(mingw / "x86_64-w64-mingw32-clang"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-cast-function-type",
                            "-o", str(t / "dockhost.exe")] + sorted(str(f) for f in (t / "src").glob("*.c")) + ["-ladvapi32"],
                           capture_output=True, text=True)
        check("the host compiles with build/madeira-dock/build.sh's flags", b.returncode == 0 and (t / "dockhost.exe").is_file(), b.stderr[-1500:])
else:
    print("skip the Dock compile: no llvm-mingw at hand")

print("PASS: Dock user arguments" if ok else "FAILED: Dock user arguments")
sys.exit(0 if ok else 1)
