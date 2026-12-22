# AGENTS.md

Notes for people and agents working on this repository: what it is, how it is maintained, how to build it, and what is known about the parts that have been investigated.

## What this repository is

- A fork of BCD, which was published at `thebcd69/bcd-games` (now deleted). BCD is itself a fork of Madeira (https://github.com/willfaust/Madeira, by Will Faust and contributors), which is still public.
- BCD runs Windows games on iPhone and iPad: Wine, FEX-Emu (x86 emulation on ARM64EC), DXMT and KosmicKrisp / MoltenVK (Direct3D and Vulkan on Metal), and a headless Steam client (BCD Dock).
- The last BCD release merged here is 0.1.1023 (2026-12-19). Its Madeira base is Madeira commit 279fd0f8 (2026-10-15); later Madeira changes are not merged.
- The submodules are BCD's forks, re-hosted from local clones after the originals were deleted:

| Path | Upstream project | Repository | Branch pinned by `main` |
| --- | --- | --- | --- |
| `wine` | Wine | https://github.com/ssig33/bcd-wine | `wine-12.0-rc2-ios` |
| `FEX` | FEX-Emu | https://github.com/ssig33/bcd-fex | `ios-port-2612` |
| `dxmt` | DXMT | https://github.com/ssig33/bcd-dxmt | `ios-port` |
| `madeira-dock` | Madeira Dock | https://github.com/ssig33/bcd-dock | `main` |

  Every submodule commit pinned by this repository since BCD 0.1.573 is reachable from those branches. Older pins (from Madeira's history) are in Madeira's own forks under `willfaust/`.

## Maintenance policy

- No IPA releases. Builds are made locally and installed on one's own devices.
- Keep following upstream dependencies (Wine, FEX-Emu, DXMT, Mesa / KosmicKrisp, MoltenVK, Apple's toolchain and Metal Shader Converter) and keep improving game compatibility.
- Commit each change on its own, with a message that says what it does. Do not imitate BCD's public history, where each release was one squashed snapshot ("BCD 0.1.N", "Built from the private tree's <hash>") of a private tree.
- Sign off commits (`git commit -s`, DCO), as `CONTRIBUTING.md` asks.
- Do not commit build output (DLLs, logs, symbol lists, the stamped `Info.plist`). Build output goes to ignored paths; a prebuilt file the build needs goes into the prebuilt seed (see "Prebuilt seed").

## How BCD was maintained (and what to continue)

### Submodule forks

- Wine: upstream source is imported whole as one commit ("Import upstream Wine 12.0-rc2 (sha256 …)") and the iOS changes are applied on top. BCD 0.1.1023 moved from the Wine 11 based `madeira-lgpl` branch to Wine 12.0-rc2.
- FEX-Emu: a new branch per upstream release (`ios-port-2607`, then `ios-port-2612`), keeping upstream history.
- Besides commits in the submodule forks, many changes are applied at build time by patch scripts: `tools/patch-*.py` (about 270: Wine 90, FEX 55, DXMT 45, winemetal 34, Dock 16, …). The workflow expects the submodules to be pristine when it applies them.
- Each submodule fork has a `LICENSE-MADEIRA.md` recording where changes came from.

### Pinned dependencies

- Everything fetched from outside is pinned by SHA-256 and checked during the build (`third-party/*/SHA256SUMS`, `build/madeira-d3d12/deps.sh`, …).
- Apple's Metal Shader Converter is pinned in `build/madeira-d3d12/deps.sh`: the installer package and the macOS and iOS dylibs inside it (currently 4.0 beta 4). The package comes from developer.apple.com (Apple Developer Program). The iOS dylib, `app/Madeira/d3d12/libmetalirconverter.dylib`, is distributed under Apple's agreement and is not committed; place it before building. Moving to a newer converter means updating those hashes (and possibly code, if the API changed); a different converter also invalidates every cached shader.
- Toolchain changes (Xcode, Homebrew's llvm and meson) are absorbed by workflow steps (for example Xcode 27's Metal atomics and its `ld` refusing `-z`).

### Compatibility work

- The main work is finding why a game fails and fixing Wine / FEX / DXMT / the driver layers. Changes land mostly in `app/Madeira`, `build/` (`ntdll-unix`, `win32u-unix`, `wineserver`, `wine12`, …), `tools/` (patches) and `tests/`.
- Every fix comes with a check: `tests/host/` holds about 1000 files (890 Python scripts), run by the workflow's "Check …" steps (681 of its 894 steps). They verify, for example, that a patch applied, that a DLL is in the app, or that imports resolve.
- Per-game settings were shipped in two signed lists, fetched by the app:
  - Recommended settings, `recommended/recommendations.json` (+ `.sig`, Ed25519, `tools/publish-recommendations.py`): environment variables and switches per game, sometimes limited to a build range (`minBuild`).
  - Compatibility list, `recommended/compatibility.json` (+ `.sig`, `tools/prepare-compatibility.py`, `tools/audit-compatibility-inbox.py`): user reports, reviewed.

### Release machinery (not continued)

- `docs/local-build/BUILD-NUMBER` numbers builds; `.github/workflows/build-ipa.yml` produced an unsigned IPA and `BCD-source.tar.xz` for GitHub Releases.
- `.github/workflows/altsource.yml` published an AltStore / SideStore source hourly to GitHub Pages (disabled in this repository).
- `tools/sign-and-publish-ota.sh` signed builds for over-the-air installs from a private bucket.

## What broke when `thebcd69` disappeared

- The app fetches the recommended settings and the compatibility list from `raw.githubusercontent.com/thebcd69/bcd-games/main/recommended/` (`app/Madeira/GameRecommendationsSource.swift`, `app/Madeira/BCDCompatibilityLive.swift`), and verifies the recommendations with `RecommendationsSignature.publicKey`. The matching private key is not available. Updating these lists needs a new location and a new key.
- About 60 references to `https://github.com/thebcd69/bcd-games` (issues, releases) remain in the app and the README.
- Issue numbers below (#25, #100, #104) refer to BCD's former issue tracker.

## Licensing

- `LICENSE` (GPL-3.0) and `CONTRIBUTING.md`: Madeira's code is GPL-3.0-or-later with the Madeira Converter Exception (`LICENSE-EXCEPTION.md`), which permits combining with Apple's Metal Shader Converter and system frameworks.
- `LICENSE-BCD.md`: files whose header carries the "BCD Material" line are GPL-3.0-only with additional terms:
  - keep their copyright line and BCD Material line;
  - mark modifications with a date (in the file header, or in the distributed version-control history);
  - do not present a modified version as the official BCD ("a fork of BCD" is fine);
  - do not use the names "BCD" or "thebcd69", or BCD's icon, to endorse or promote, or as a trademark.
- Files of other projects changed by BCD carry a "Modified by BCD <date>" note; follow the same practice.
- FEX-Emu's upstream does not accept AI-generated code; do not send such changes there.

## Building on a Mac

The build is `.github/workflows/build-ipa.yml`. `tools/local-build/run-workflow.py` runs its `run:` steps on a Mac in the order a GitHub runner would, and stops before "Archive (unsigned)".

- Skipped: `uses:` steps (checkout, cache, artifact), "Select newest Xcode" (the current Xcode is used), "Check …" steps unless `--checks`.
- Emulated: `GITHUB_ENV` / `GITHUB_PATH` / `GITHUB_OUTPUT`, `if:`, `continue-on-error`, `${{ … }}`. Caches never hit.
- State is `tools/local-build/state.json`, one log per step in `tools/local-build/logs/`. State is keyed by step number: when the workflow gains or loses steps, delete `state.json` and run from the start.

### Prebuilt seed

`app/Madeira/{arm64ec,aarch64,i386}-windows` and `app/Madeira/nls` are not tracked. The workflow's first step, "Fetch the prebuilt seed" (`tools/fetch-prebuilt-seed.sh`), empties them and unpacks the archive pinned in `build/prebuilt-seed.txt` (URL and SHA-256; cached in `~/.cache/bcd-prebuilt`). The build then writes its output there. Part of the seed is rebuilt; the rest is used as is (for example the 64-bit `ntdll.dll` and `shell32.dll`, the committed DXMT set used unless `MADEIRA_DXMT_FRESH = 1`, and the test programs).

To change a file the build does not produce (for example after rebuilding the test programs with `tools/build-dx-tests.sh`), make a new seed instead of committing binaries: pack the four directories in their pre-build state into `madeira-windows-seed-N.tar.xz`, publish it as a release asset of https://github.com/ssig33/bcd-prebuilt, and update `build/prebuilt-seed.txt`.

Build logs at the top level (`*.log`, `defined-syms.txt`) are ignored too.

### Prerequisites

- Xcode (checked with 27.3), an Apple Development certificate, and the device registered in the team.
- `xcodebuild -downloadComponent MetalToolchain`
- `brew install llvm@22` (for KosmicKrisp and DXC; the workflow installs bison, llvm, lld, ninja, meson and the rest with Homebrew).
- A pip cmake for FEX's mingw builds:

```sh
uv venv tools/local-build/cmake-venv
uv pip install --python tools/local-build/cmake-venv/bin/python cmake
```

- The Metal Shader Converter iOS dylib, from the pinned package:

```sh
pkgutil --expand-full "Metal Shader Converter 4.0 beta 4.pkg" /tmp/msc
cp /tmp/msc/MetalShaderConverter.pkg/Payload/usr/local/lib_iOS/libmetalirconverter.dylib app/Madeira/d3d12/libmetalirconverter.dylib
bash build/madeira-d3d12/deps.sh   # checks the hashes
```

### Running

```sh
git clone --recursive https://github.com/ssig33/bcd-games.git
uv run --script tools/local-build/run-workflow.py              # resume from the first step not done
uv run --script tools/local-build/run-workflow.py --list       # steps and their state
uv run --script tools/local-build/run-workflow.py --redo 280-283,455
uv run --script tools/local-build/run-workflow.py --from N     # forget steps >= N
```

After changing sources, `--redo` the steps that build the changed part, then make the signed build. Swift / Objective-C changes need only the signed build.

### Local overrides

`LOCAL_OVERRIDES` in `run-workflow.py` absorbs differences from the GitHub runner, keyed by step name (update the keys when the workflow renames a step):

- "Build KosmicKrisp for iOS": `KK_LLVM_CONFIG=/opt/homebrew/opt/llvm@22/bin/llvm-config`; Homebrew's llvm is 23 and the script supports only 21 and 22.
- The two "Build xtajit…" steps: the pip cmake first on `PATH`, `/opt/homebrew/bin` replaced by a directory of symlinks to it, `/opt/homebrew/sbin` removed. Otherwise CMake searches `/opt/homebrew`, picks up Homebrew's `fmt`, and FEX's configure fails.
- "Build dxcompiler.dll …": `/opt/homebrew/opt/llvm@22/bin` first on `PATH`; DXC checks generated headers against clang-format's output, and llvm 23's clang-format formats differently.

### Known differences from CI

- "Build LLVM 15.0.7 for iOS", "Build d3d8to9.dll" and "Build cnc-ddraw.dll" fail under `continue-on-error`. d3d8to9 and cnc-ddraw fail their `SHA256SUMS` check (`third-party/d3d8to9`, `third-party/cnc-ddraw` lack `README.md` and `LICENSE.md`), so only `env.MADEIRA_D3D8 = d3d9` and `env.MADEIRA_DDRAW = cnc` stop working. Whether the LLVM step succeeds from a completely fresh clone has not been checked.
- The workflow rewrites `app/Madeira/Info.plist` (the build number) and the submodules (patches). This is what CI does; keep them while building.

### Rebuilding in the same tree

The workflow assumes one pass over a pristine clone. Rebuilding in the same tree fails in these ways:

- Patches are applied to the submodules during the build. Re-running part of the build applies them twice, and steps such as "Build d3d11-src.dll" refuse to build ("the submodule is not pristine"). To start over: `git reset --hard && git clean -fd` in each submodule, `git submodule update --init --recursive`, delete `state.json`, run from the start.
- A leftover `research/freetype` makes the clone step fail; delete it.
- After an Xcode or Homebrew meson update, build directories made with the old SDK or meson fail; delete them so they are recreated: `build/mesa-ios/obj`, `toolchains/kosmickrisp/playport/build-ios`, `toolchains/kosmickrisp/playport/build-native`, `wine/build-arm64ec`, `wine/build-i386`, `FEX/build-arm64ec`, `FEX/build-wow64`, `dxmt/build-pe-i386`.

### Signed build and install

Keep the signing script out of the repository (`tools/local-build/sign-install.sh` is ignored). What it has to do:

- Use `archive`, not `build`: `build` adds `Madeira.debug.dylib` and the app aborts at launch (`abort_could_not_find_entry_point___debug_dylib`).

```sh
xcodebuild -project app/Madeira.xcodeproj -scheme Madeira -sdk iphoneos -configuration Debug \
  -destination 'generic/platform=iOS' -allowProvisioningUpdates \
  DEVELOPMENT_TEAM=<team> MADEIRA_BUNDLE_IDENTIFIER=<bundle id> CODE_SIGN_STYLE=Automatic \
  archive -archivePath build/xcode-derived/Madeira-signed.xcarchive
xcrun devicectl device install app --device <device> \
  build/xcode-derived/Madeira-signed.xcarchive/Products/Applications/Madeira.app
```

- During the build, change the MemoryHost extension's bundle ID in `app/Madeira.xcodeproj/project.pbxproj` from `com.thebcd69.bcd.MemoryHost` to `$(MADEIRA_BUNDLE_IDENTIFIER).MemoryHost`, and restore it afterwards: an embedded extension's ID must start with the app's ID.
- The extensions (JITHelper, MemoryHost) are signed with the team's wildcard provisioning profile. An old wildcard profile that does not include the device makes the install fail with `0xe8008012 (This provisioning profile cannot be installed on this device.)`. Move it out of `~/Library/Developer/Xcode/UserData/Provisioning Profiles/` and rebuild; Xcode fetches a new one.
- `devicectl device process launch` fails while the device is locked.

### Reading logs from the device

The app's data container is readable with `devicectl` for a development-signed build:

```sh
xcrun devicectl device info files --device <device> --domain-type appDataContainer \
  --domain-identifier <bundle id> --subdirectory Documents/logs
xcrun devicectl device copy from --device <device> --domain-type appDataContainer \
  --domain-identifier <bundle id> --source "Documents/logs/<file>" --destination <dir>
```

- `Documents/logs/<exe>-<date>.txt`: one game session.
- `Documents/bcd-log.txt`, `Documents/bcd-log.prev.txt`: the app's log.
- `Documents/bcd.cfg`: global settings. `Documents/bcd-library.json`: the library.
- `Library/Application Support/GameConfigs/<hash>.cfg`: per-game settings.
- The Windows prefix is `Documents/wine/drive_c` (Steam games under `Program Files (x86)/Steam/steamapps/common/`). `devicectl device copy to` writes files back.

## Controllers

### Paths a gamepad takes

- `app/Madeira/GamepadInput.swift` reads pads with the GameController framework and publishes their state to up to four XInput slots (log: `[xinput] ml2190 app slot=N sticks`).
- XInput: `wine/dlls/xinput1_3/main.c` reads the app's state through `win32u`, without any HID device.
- By default (XInput mode) there is no HID device, so raw input, HID and Wine's Windows.Gaming.Input (WGI) see no pad.
- `env.MADEIRA_PAD_MODE` changes how player 1 is presented:
  - `hid` / `dualsense` / `generic`: `build/wineserver/hidpad_ios.c` creates an HID device inside wineserver; player 1 leaves XInput.
  - `xbox360`: stays on XInput and adds an HID device 045E:028E (IG_00).
  - IDs: `build/hidpad/hidpad_ids.h`; registry side: `build/ntdll-unix/server_ios.c`.
- DirectInput: `env.MADEIRA_DINPUT_PAD = 1` adds a virtual joystick (`wine/dlls/dinput/joystick_ios.c`).
- WGI: `env.MADEIRA_WGI_HOST_PADS = 1` (below).
- BCD Dock runs Valve's `steamclient64.dll` headless; which devices Steam Input sees cannot be told from this repository.

### `MADEIRA_WGI_HOST_PADS`

- `tools/patch-wine-wgi-host-pads.py` patches Wine's `dlls/windows.gaming.input` (`provider.c`, `main.c`); built by `tools/build-wine-extra-dlls.sh`.
- Off: unchanged behaviour. Wine's WGI only picks up HID devices, so by default WGI shows no pad.
- `MADEIRA_WGI_HOST_PADS=1`: uses `XInputGetState` / `XInputSetState` from `xinput1_4.dll`. A monitor thread checks slots 0–3 every 0.5 s and publishes each connected slot as a WGI Gamepad ("Controller (Xbox 360 For Windows)", 045E:028E); the first check runs before `DllGetActivationFactory` returns. Rumble goes back through `XInputSetState`. Logs: `[wgi-host] XInput pads are published …`, `[wgi-host] XInput slot N connected …`.
- Only the WGI DLL changes; XInput, DirectInput, HID, raw input and Steam Input are untouched.
- Helps games that read pads through WGI and not XInput. It is set for 19 games in the recommended settings (Horizon series, Ratchet & Clank, Megabonk, MARVEL Cosmic Invasion, Vampire Crawlers, FUMES, HASTE, Schedule I, Slime Rancher 2, …). Sign that it may help: the game log has `RoGetActivationFactory (L"Windows.Gaming.Input.Gamepad"` and no `[wgi-host]`. No auto-tune rule adds it (`build/tools/autotune_rules.py`).
- Does not help: SDL's raw input path (Hades), games that take pads from the Steam Input API.
- Side effects (why it is off by default): games reading both XInput and WGI may see the pad twice; the pad always looks like an Xbox 360 pad (Xbox button glyphs, no DualSense features); it loads and calls `xinput1_4.dll` in the game process, so overlays hooking XInput can interfere.
- Verified: CRYMELIGHT (Steam 3891160, Unity, started through BCD Dock, Pro Controller over Bluetooth). Without the variable, input reached XInput slot 0 and the game asked for `Windows.Gaming.Input.Gamepad` and `RawGameController`, but the pad did nothing. With `env.MADEIRA_WGI_HOST_PADS = 1` the log shows `[wgi-host] XInput slot 0 connected: a Windows.Gaming.Input gamepad` and the pad works. Steam Input through the Dock did not get in the way.

### Raw input pads (Hades, #100)

- Cause: Hades reads pads with SDL2. With SDL's RAWINPUT driver enabled, SDL's XInput driver leaves Xbox pads to RAWINPUT; BCD's default pad exists only on XInput, so neither driver picks it up. The reporter's workaround `env.SDL_JOYSTICK_RAWINPUT = 0` is consistent with this.
- With `env.MADEIRA_PAD_MODE = xbox360` the HID device appears, but input still did not arrive:
  - the wineserver HID pad has no hidclass.sys, so nothing sent its input reports as `WM_INPUT` (RIM_TYPEHID);
  - SDL2 (`SDL_rawinputjoystick.c`) reads axes as `(Uint16)RawValue - 0x8000`, while the Xbox 360 descriptor declared -32768..32767, which skewed the sticks.
- Fix:
  - `build/wineserver/queue_ios.c`: `madeira_hid_rawinput_listeners` counts processes that registered the usage (and can log their flags and targets); `madeira_queue_hid_rawinput` delivers a report as `WM_INPUT`, the way hidclass.sys's `hid_device_queue_input` does.
  - `build/wineserver/hidpad_ios.c`: a timer, running only while an HID pad exists, checks for listeners every 250 ms; while there are listeners it sends new state every 4 ms, and once when a listener appears.
  - `build/hidpad/hidpad_reports.h`: Xbox 360 X, Y, Rx, Ry, Z become 0..65535 (centre 0x8000). DualSense and the generic gamepad are unchanged.
  - Logs (`[hid-raw]`): ready, listener count changes with each listener's flags, the first 8 reports, reasons a report was not sent, reports per minute (up to 30 lines).
- Where it lives:
  - Branch `rawinput-pads` (on BCD 0.1.1012): default behaviour unchanged; Hades (Steam 1145360) gets `env.MADEIRA_PAD_MODE = xbox360` in the recommended settings; tests updated (`check-hidpad.py`, `check-game-recommendations.py`). The per-minute log line is in the new timer, not in `hidpad_stats` (`check-hidpad-minute.py` extracts and compiles `hidpad_stats`), and the message variable is `hid_msg` (`check-hardware-input.py` looks for the first `dispatch_rawinput_message( desktop, &raw_msg );`). Not tested on a device; checked with `clang -fsyntax-only` using wineserver's build options.
  - `main` (commit "Send the HID pad's reports as WM_INPUT; … (local test)"): the version tested on a device. `GamepadInput.swift` also presents the Xbox 360 HID device for games without `MADEIRA_PAD_MODE` (log: `source=default-rawinput`).
- Verified on a device with Hades and a Pro Controller: `[hid-raw] listener pid=… flags=0x2100 INPUTSINK DEVNOTIFY`, SDL's `Gamepad added: … GUID = 030000005e0400008e02000014017200` through RAWINPUT, `[hid-raw] minute #1: listeners=1 wm-input-sent=676 not-sent=0`, and the pad works.

### Unresolved: DYNASTY WARRIORS: ORIGINS, NINJA GAIDEN Σ2 (#104)

- The game loads XInput and input reaches slot 0, yet the pad does nothing.
- The reporter suspected Steam Input; no log supports it yet.
- Related: #25 (MARVEL Cosmic Invasion), where pads were ignored through the Dock even with WGI published; its Steam Input part was closed unresolved.
- Next: check the game log for a request for `Windows.Gaming.Input.Gamepad`; if present, try `MADEIRA_WGI_HOST_PADS`.
