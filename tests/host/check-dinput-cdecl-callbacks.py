#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Round 669 (agent D S4; The Wolf Among Us 4VHH72, build 665): Wine's dlls/dinput routes every call of a program's DirectInput callback
through enum_callback_wrapper (a frame that restores ESP), so a cdecl callback does not unbalance the stack of Wine's ANSI shim. Checks, on
wine/ (or WINE_SRC): the change's marker is there; no direct call of a program's callback is left at the 18 sites; the five-argument twin
exists for both i386 compilers (MSVC mode, which the farm uses, and GNU C); CI runs this check; and, with llvm-mingw and an i386 build tree,
the files compile for i386 and aarch64 and the i386 ANSI EnumDevices callback calls the wrapper."""
import os, subprocess, sys, tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + ("" if cond or not detail else "\n     " + str(detail)[-1500:]))
    ok = ok and bool(cond)


wine = next((c for c in (R / "wine", Path(os.environ.get("WINE_SRC", "/nonexistent")), Path.home() / "madeira-bcd/wine")
             if (c / "dlls/dinput/ansi.c").is_file()), None)
FILES = ["dlls/dinput/dinput_private.h", "dlls/dinput/dinput.c", "dlls/dinput/ansi.c", "dlls/dinput/device.c", "dlls/dinput/joystick_hid.c"]
wf = (R / "build/obj/build-definition.txt").read_text()
check("CI runs this check", "python3 tests/host/check-dinput-cdecl-callbacks.py" in wf)
if not wine:
    print("SKIP: no wine checkout (wine/, WINE_SRC or ~/madeira-bcd/wine)")
else:
    txt = {rel: (wine / rel).read_text() for rel in FILES}
    check("the source carries the dinput cdecl callbacks change", "madeira-bcd: dinput-cdecl-callbacks-v1" in txt["dlls/dinput/dinput_private.h"])
    check("no program callback is called directly at the 18 sites",
          "params->callback(" not in txt["dlls/dinput/ansi.c"] and "params->callback(" not in txt["dlls/dinput/device.c"]
          and "callback( &info, context )" not in txt["dlls/dinput/device.c"]
          and "ret = callback( &object_params.instance" not in txt["dlls/dinput/dinput.c"]
          and "if (callback( &effect->" not in txt["dlls/dinput/joystick_hid.c"]
          and sum(t.count("enum_callback_wrapper") for t in txt.values()) >= 18 + 6)
    d = txt["dlls/dinput/dinput.c"]
    check("the five-argument twin exists for MSVC mode (the farm's) and GNU C, pushing 5 arguments and returning through leave",
          "__declspec(naked) BOOL enum_callback_wrapper5(" in d and "__ASM_GLOBAL_FUNC( enum_callback_wrapper5," in d
          and d.count("push [ebp+28]") == 1 and '"pushl 28(%ebp)\\n\\t"' in d)
    tc = next(iter(sorted((Path.home() / "madeira-bcd/toolchains").glob("llvm-mingw-*/bin"))), None)
    inc = wine / "build-i386/include"
    if not tc or not inc.is_dir():
        print("SKIP: no llvm-mingw or no i386 build tree: the files are not compiled")
    else:
        env = dict(os.environ, PATH=str(tc) + os.pathsep + os.environ["PATH"])
        with tempfile.TemporaryDirectory() as tmp:
            def cc(arch, src, out):
                tgt = "i686-windows" if arch == "i686" else "aarch64-windows"
                r = subprocess.run([f"{arch}-w64-mingw32-clang", "-c", str(src), "-o", str(out), f"-I{src.parent}", f"-I{inc}", f"-I{wine}/include",
                                    f"-I{wine}/include/msvcrt", "-D_UCRT", "-D__WINESRC__", "-DDIRECTINPUT_VERSION=0x0700", "-D__WINE_PE_BUILD",
                                    "-target", tgt, "--no-default-config", "-Wall", "-O2", "-fno-strict-aliasing"], capture_output=True, text=True, env=env)
                return r.returncode, r.stderr
            for arch in ("i686", "aarch64"):
                for name in ("ansi", "device", "dinput", "joystick_hid"):
                    rn, en = cc(arch, wine / f"dlls/dinput/{name}.c", Path(tmp) / f"n-{arch}-{name}.o")
                    check(f"{arch} {name}.c compiles", rn == 0, en[-1200:])
            dis = subprocess.run([str(tc / "llvm-objdump"), "-dr", str(Path(tmp) / "n-i686-ansi.o")], capture_output=True, text=True).stdout
            body = dis[dis.find("<_enum_devices_wtoa_callback@8>:"):]
            body = body[:body.find("\n\n")]
            check("i386: the ANSI EnumDevices callback calls the program through _enum_callback_wrapper", "_enum_callback_wrapper" in body, body[-800:])
print("PASS: dinput cdecl callbacks" if ok else "FAILED: dinput cdecl callbacks")
sys.exit(0 if ok else 1)
