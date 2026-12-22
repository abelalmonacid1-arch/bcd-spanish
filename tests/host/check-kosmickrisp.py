#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""KosmicKrisp in BCD: the third word of a game's `vulkan` line (docs/VULKAN.md).

`vulkan = kosmickrisp` runs Wine's Vulkan on Mesa's KosmicKrisp (gl/libvulkan_kosmickrisp.dylib, Vulkan on Metal 4) instead of MoltenVK.
The route is Madeira's (pull request #462); the Mesa source is the pinned worktree build/src/mesa-kosmickrisp (build/pins.txt, tools/src.sh):
Mesa 26.3.0-devel with the Playport authors' changes and BCD's, from the bcd-mesa fork. check-playport-mesa-profile.py checks the
build route. This file checks BCD's parts:

  - nothing changes without the word: the session function still has its one "off" path, MoltenVK's line is untouched, and a library
    this device cannot load (below iOS 26, or no Metal 4 GPU) or that the build does not bundle leaves Vulkan off with a log line;
    MoltenVK is never taken in its place;
  - the shader cache variables are set only for a KosmicKrisp session, never over an existing value or in a session with BCD's OpenGL on,
    and the session's end removes exactly what was set;
  - the game page offers the driver choice only where the library is bundled and the device can run it; everywhere else the switch of
    build 646 is what it was; the settings catalog lists the word; a downloaded list still may choose only moltenvk;
  - the build: the pins of the Mesa worktree and of the host libraries of Mesa's kernel compiler (LLVM 22 only), the wrapper's checks
    of the result, its job limit, iOS 26.0 as the library's minimum, the OSMesa build's own worktree, the make step with a failure
    that only warns and removes the library, mk/checks.txt, the packaging check, the licence text's place and .gitignore.
With a built library at app/Madeira/gl/ (a build tree), the packaging rules are run on it too.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[2]
failures = 0


def check(what, ok, detail=""):
    global failures
    print(("ok   " if ok else "FAIL ") + what + (("\n     " + str(detail)[:1200]) if detail and not ok else ""))
    if not ok:
        failures += 1


def body(text, start, end="\n}\n"):
    i = text.find(start)
    return "" if i < 0 else text[i:text.find(end, i) + len(end)]


bridge = (R / "app/Madeira/WineProcessBridge.m").read_text()
setup = body(bridge, "static void bcd_vulkan_session_setup(")
gate = body(bridge, "static const char *bcd_kosmickrisp_unusable(void)")
check("the device question: iOS 26 and a GPU of the Metal 4 family, else a reason for the log",
      "if (@available(iOS 26.0, *)) {" in gate and "[device supportsFamily:MTLGPUFamilyMetal4]" in gate
      and gate.count("return NULL;") == 1 and gate.count('return "') == 2 and "#import <Metal/Metal.h>" in bridge, gate)
i_word = setup.find('else if (!strcmp(want, "kosmickrisp")) lib = [driverRoot stringByAppendingPathComponent:@"gl/libvulkan_kosmickrisp.dylib"];')
i_gate = setup.find('if (lib && !strcmp(want, "kosmickrisp") && access(lib.fileSystemRepresentation, R_OK) == 0) {')
i_off = setup.find("    if (!lib) {\n        unsetenv(\"MADEIRA_VULKAN_LIBRARY\");\n        return;\n    }")
i_missing = setup.find("if (access(lib.fileSystemRepresentation, R_OK) != 0 ||")
i_on = setup.find('setenv("MADEIRA_VULKAN_LIBRARY", lib.UTF8String, 1);')
check("a bundled KosmicKrisp this device cannot load turns the session's Vulkan off before anything is exported, with the reason in the log",
      0 < i_word < i_gate < i_off < i_missing < i_on
      and "const char *why = bcd_kosmickrisp_unusable();" in setup[i_gate:i_off]
      and 'dprintf(STDERR_FILENO, "[WineProc] vulkan=kosmickrisp: Vulkan stays off, %s\\n", why);\n            lib = nil;' in setup, setup[:2500])
check("...and nothing else of the session function changed its shape: two off paths, MoltenVK's line as it was, no fallback to MoltenVK",
      setup.count('unsetenv("MADEIRA_VULKAN_LIBRARY");') == 2
      and 'if (!strcmp(want, "moltenvk")) lib = [driverRoot stringByAppendingPathComponent:@"gl/libMoltenVK.dylib"];' in setup
      and setup.count("libMoltenVK.dylib") == 1)
cache = setup[i_on:]
check("the shader cache: only for kosmickrisp, in Library/Caches/KosmicKrisp, never over a value that is there, never with BCD's OpenGL on",
      cache.find('if (!strcmp(want, "kosmickrisp")) {') < cache.find('setenv("MESA_SHADER_CACHE_DIR"')
      and '!getenv("MESA_SHADER_CACHE_DIR") && !getenv("MADEIRA_GL_BACKEND")' in cache
      and 'stringByAppendingPathComponent:@"KosmicKrisp"]' in cache and "NSCachesDirectory" in cache
      and 'if (!getenv("MESA_SHADER_CACHE_MAX_SIZE")) {\n                setenv("MESA_SHADER_CACHE_MAX_SIZE", "512M", 1);' in cache
      and len(re.findall(r'(?<!un)setenv\("MESA_SHADER_CACHE_DIR"', bridge)) == 1
      and len(re.findall(r'(?<!un)setenv\("MESA_SHADER_CACHE_MAX_SIZE"', bridge)) == 1, cache[:1800])
end = body(bridge, "static void wine_session_end(void)\n{")
check("...and the session's end removes exactly the variables this file set",
      'if (g_kk_cache_dir_set) { unsetenv("MESA_SHADER_CACHE_DIR"); g_kk_cache_dir_set = 0; }' in end
      and 'if (g_kk_cache_size_set) { unsetenv("MESA_SHADER_CACHE_MAX_SIZE"); g_kk_cache_size_set = 0; }' in end
      and bridge.count('unsetenv("MESA_SHADER_CACHE_DIR")') == 1 and bridge.count('unsetenv("MESA_SHADER_CACHE_MAX_SIZE")') == 1)
gl = (R / "build/win32u-unix/opengl_ios.c").read_text()
check("(the reason for that care: the OpenGL driver takes an existing MESA_SHADER_CACHE_DIR as it is)",
      "An existing MESA_SHADER_CACHE_DIR" in gl and 'getenv( "MESA_SHADER_CACHE_DIR" )' in gl)

page = (R / "app/Madeira/BCDGamePageLive.swift").read_text()
d3d = page[page.index("private func direct3D("):page.index("// MARK: Compatibility")]
usable = body(page, "    static let kosmicKrispUsable: Bool = {", "\n    }()\n")
check("the game page asks the same question once: the bundled file, iOS 26, a Metal 4 GPU",
      'appendingPathComponent("libvulkan_kosmickrisp.dylib")' in usable and "if #available(iOS 26.0, *) { return MTLCreateSystemDefaultDevice()?.supportsFamily(.metal4) ?? false }" in usable
      and usable.rstrip().endswith("return false\n    }()") and "import Metal\n" in page, usable)
# BCD 2026-12-16. Only Wine 12 can offer the two MoltenVK choices without Metal 4.
common = (R / "app/Madeira/BCDGamePage.swift").read_text()
choice = body(common, "    static func row(value: String, patched: Bool, kosmic: Bool, shared: Bool)", "\n    }\n")
check("the driver gate restricts KosmicKrisp to Metal 4 and offers patched MoltenVK when bundled",
      'BCDVulkanOptions.row(value: profile.get("vulkan") ?? "", patched: Self.patchedMoltenVKBundled,' in d3d
      and 'kosmic: Self.kosmicKrispUsable, shared: true) ??\n            Self.toggle("vulkan"' in d3d
      and 'guard kosmic || (shared && (patched || optionalDriver)) else { return nil }' in choice
      and 'if kosmic { choices.append(BCDGameChoice(value: "kosmickrisp"' in choice
      and d3d.index("Self.line(BCDOpenGL.key") < d3d.index("BCDVulkanOptions.row") < d3d.index('Self.toggle("nvidia"'))
check("...the choice is Off, MoltenVK, KosmicKrisp (and, from build 669, MoltenVK (patched) where the build has it) on the game's own `vulkan` line, with an id of its own",
      'BCDGameChoice(value: "", label: "Off"), BCDGameChoice(value: "moltenvk", label: "MoltenVK")' in choice
      and 'BCDGameChoice(value: "kosmickrisp", label: "KosmicKrisp")' in choice and 'BCDGameSetting(id: "vulkan.driver"' in choice
      and '        case "vulkan.driver":' in page
      and 'setLine(game, "vulkan", value == "moltenvk" || value == "moltenvk-patched" || value == "kosmickrisp" ? value : "")' in page
      and 'setLine(game, "vulkan", on ? "moltenvk" : "")' in page, choice)

gen = (R / "build/tools/gen-config-catalog.py").read_text()
check("the settings catalog lists the word and what it needs",
      '("kosmickrisp", "Vulkan on Metal 4 (Mesa KosmicKrisp; iOS 26)")' in gen and "it needs iOS 26 " in gen
      and '("moltenvk", "Vulkan on Metal (MoltenVK)")' in gen)
policy = (R / "app/Madeira/GameRecommendationsList.swift").read_text()
# Round 668 (G2 S1; Enshrouded 7Q88YK, PNJPSK): a list may also choose kosmickrisp, for a game MoltenVK cannot run (no drawIndirectCount);
# its line carries minBuild 668, so an older build, whose policy refuses the word, never reads it.
check("a downloaded list may set vulkan to moltenvk, to kosmickrisp from build 668 (a game MoltenVK cannot run) and to moltenvk-patched from build 669",
      'if key == "vulkan" {' in policy and 'guard value == "moltenvk" || value == "moltenvk-patched" || value == "kosmickrisp" else {' in policy
      and all((c.get("minBuild", 0) if isinstance(c, dict) else 0) >= 668
              for r in json.loads((R / "recommended/recommendations.json").read_text())["rules"] for c in r["config"]
              if "vulkan = kosmickrisp" in (c["line"] if isinstance(c, dict) else c)))

mesa = R / "build/mesa-ios"
wrapper = (mesa / "build-kosmickrisp-bcd.sh").read_text()
recipe = (mesa / "build-kosmickrisp.sh").read_text()
pins = {l.split()[0]: l.split()[1:] for l in (R / "build/pins.txt").read_text().splitlines() if l.strip() and not l.startswith("#")}
host_pins = ("spirv-tools", "spirv-headers-tools", "spirv-llvm-translator", "spirv-headers-translator")
check("build/pins.txt pins the Mesa source to a commit of the bcd-mesa fork, and the four host libraries of Mesa's kernel compiler to commits",
      pins.get("mesa-kosmickrisp", [""])[0] == "https://github.com/ssig33/bcd-mesa"
      and all(n in pins and re.fullmatch(r"[0-9a-f]{40}", pins[n][1]) for n in ("mesa-kosmickrisp",) + host_pins),
      {n: pins.get(n) for n in ("mesa-kosmickrisp",) + host_pins})
src = R / "build/src/mesa-kosmickrisp"
if not (src / "src/kosmickrisp/meson.build").is_file():
    subprocess.run(["bash", str(R / "tools/src.sh"), "mesa-kosmickrisp"], capture_output=True, text=True)
check("the worktree build/src/mesa-kosmickrisp is Mesa 26.3.0-devel with KosmicKrisp, at the pinned commit",
      (src / "src/kosmickrisp/meson.build").is_file() and (src / "VERSION").read_text().strip() == "26.3.0-devel"
      and subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
      == pins.get("mesa-kosmickrisp", ["", ""])[1])
check("the wrapper builds that worktree, with the shader cache on, and the host libraries from their pinned worktrees",
      'SRC="$("$R/tools/src.sh" mesa-kosmickrisp)"' in wrapper and 'export KK_MESA_SRC="$SRC"' in wrapper
      and 'export KK_SHADER_CACHE="${KK_SHADER_CACHE:-enabled}"' in wrapper
      and all(f'"$R/tools/src.sh" {n})' in wrapper for n in host_pins)
      and 'SRC="${KK_MESA_SRC:?KK_MESA_SRC names the Mesa source}"' in recipe)
check("the translator is the one for LLVM 22: another LLVM is refused, and its SPIRV-Headers pin must be the revision it names",
      '[ "$LLVM_MAJOR" = 22 ] ||' in wrapper and "spirv-headers-tag.conf" in wrapper
      and '= "$(git -C "$TRANSLATOR_HEADERS" rev-parse HEAD)" ]' in wrapper)
check("the result is checked (arm64, iOS 26.0, the two entry points), the licence text is Mesa's own, the version file names the commit",
      '[ "$archs" = arm64 ] ||' in wrapper and '[ "$minos" = 26.0 ] ||' in wrapper
      and "for symbol in _vkGetInstanceProcAddr _vkGetDeviceProcAddr; do" in wrapper
      and 'cp "$SRC/docs/license.rst" "$R/app/Madeira/licenses/KosmicKrisp-Mesa-license.rst"' in wrapper
      and "printf 'bcd-mesa-%s profile=playport llvm=%s\\n' \"$(git -C \"$SRC\" rev-parse HEAD)\"" in wrapper)
check("the wrapper uses at most 4 jobs by default (an 8-core build machine runs it inside the whole build) and gives Mesa's ninja the same",
      'JOBS="${JOBS:-$(n=$(sysctl -n hw.ncpu 2>/dev/null || echo 4); [ "$n" -lt 4 ] && echo "$n" || echo 4)}"\nexport JOBS' in wrapper
      and recipe.count('ninja ${JOBS:+-j "$JOBS"} -C') == 2)
check("the OSMesa build has a worktree of its own (mesa-osmesa), apart from KosmicKrisp's",
      'SRC="${MESA_SRC:-$("$R/tools/src.sh" mesa-osmesa)}"' in (mesa / "build.sh").read_text()
      and pins.get("mesa-osmesa", [""])[0] == "https://github.com/ssig33/bcd-mesa")
cross = (mesa / "kosmickrisp-ios-arm64.cross").read_text()
check("the library is compiled for iOS 26.0 and later (Metal 4)", cross.count("-miphoneos-version-min=26.0") == 6 and "version-min=1" not in cross)

ci = (R / "build/obj/build-definition.txt").read_text()
step = (R / "mk/steps/2900-kosmickrisp.sh").read_text()
check("make: mk/steps/2900-kosmickrisp.sh runs the wrapper with LLVM 22, the Mesa and host library pins, the scripts and the cross file as inputs",
      "bash build/mesa-ios/build-kosmickrisp-bcd.sh" in step and "export KK_LLVM_CONFIG=/opt/homebrew/opt/llvm@22/bin/llvm-config" in step
      and all(f"pin:{n}" in step for n in ("mesa-kosmickrisp",) + host_pins)
      and all(f in step for f in ("build/mesa-ios/build-kosmickrisp-bcd.sh", "build/mesa-ios/build-kosmickrisp.sh",
                                  "build/mesa-ios/kosmickrisp-ios-arm64.cross")), step)
check("...a failed build only warns and leaves no older library in the package",
      "# failure: warn" in step and "if ! bash build/mesa-ios/build-kosmickrisp-bcd.sh; then\n    rm -f app/Madeira/gl/libvulkan_kosmickrisp.dylib" in step
      and "    exit 1\nfi" in step, step)
check("...and mk/checks.txt runs the build route check and this file",
      "python3 tests/host/check-playport-mesa-profile.py" in ci and "python3 tests/host/check-kosmickrisp.py" in ci)
shipped = (R / "tools/check-vulkan-shipped.py").read_text()
check("the packaging check takes a bundle without the library, and refuses one whose library is not whole",
      'kk_note = "KosmicKrisp is not in this package (vulkan = kosmickrisp stays off)"' in shipped and 'if minos != "26.0":' in shipped
      and "KosmicKrisp-Mesa-license.rst is missing" in shipped and '"_vkGetInstanceProcAddr", "_vkGetDeviceProcAddr"' in shipped)
mit = (R / "app/Madeira/legal/LICENSES/MIT-Mesa-KosmicKrisp.txt").read_text()
check("the MIT text and KosmicKrisp's copyright holders are in LICENSES/ and the bundle's copy, and the short notice points at them",
      (R / "LICENSES/MIT-Mesa-KosmicKrisp.txt").read_text() == mit and "LunarG, Inc. and Google LLC" in mit and "Permission is hereby granted, free of charge" in mit and "MIT-Mesa-KosmicKrisp.txt" in shipped
      and "legal/LICENSES/MIT-Mesa-KosmicKrisp.txt" in (R / "app/Madeira/licenses/THIRD-PARTY-NOTICES.txt").read_text())
about = (R / "app/Madeira/BCDSettingsLive.swift").read_text()
check("About names the two licence texts", '"MIT-Mesa-KosmicKrisp.txt": "Mesa KosmicKrisp · MIT license"' in about
      and '"KosmicKrisp-Mesa-license.rst": "Mesa KosmicKrisp · the licenses of its parts"' in about)
ignore = (R / ".gitignore").read_text()
check("the built library and its licence text are never committed",
      "app/Madeira/gl/*.dylib" in ignore and "app/Madeira/gl/*.version" in ignore and "app/Madeira/licenses/KosmicKrisp-Mesa-license.rst" in ignore
      and subprocess.run(["git", "-C", str(R), "ls-files", "app/Madeira/gl/libvulkan_kosmickrisp.dylib"], capture_output=True, text=True).stdout.strip() == "")

lib = R / "app/Madeira/gl/libvulkan_kosmickrisp.dylib"
if lib.is_file():
    kk = subprocess.run([sys.executable, str(R / "tools/check-vulkan-shipped.py")], capture_output=True, text=True).stdout
    check("the library in this tree passes the packaging rules (arm64, iOS 26.0, entry points, version file, licence text)",
          "libvulkan_kosmickrisp" not in "\n".join(l for l in kk.splitlines() if l.startswith("FAIL")), kk)
else:
    print("skip the built library is not in this tree (the make step makes it)")

print("FAIL" if failures else "PASS")
sys.exit(1 if failures else 0)
