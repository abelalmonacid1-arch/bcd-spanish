# AGENTS.md

Notes for people and agents working on this repository: what it is, how it is maintained, how to build it, and what is known about the parts that have been investigated.

## What this repository is

- A fork of BCD, which was published at `thebcd69/bcd-games` (now deleted). BCD is itself a fork of Madeira (https://github.com/willfaust/Madeira, by Will Faust and contributors), which is still public.
- BCD runs Windows games on iPhone and iPad: Wine, FEX-Emu (x86 emulation on ARM64EC), DXMT and KosmicKrisp / MoltenVK (Direct3D and Vulkan on Metal), and a headless Steam client (BCD Dock).
- The last BCD release merged here is 0.1.1023 (2026-12-19). Its Madeira base is Madeira commit 279fd0f8 (2026-10-15); later Madeira changes are ported one by one (see "Following Madeira").
- The submodules are BCD's forks, re-hosted from local clones after the originals were deleted:

| Path | Upstream project | Repository | Branch pinned by `main` |
| --- | --- | --- | --- |
| `wine` | Wine | https://github.com/ssig33/bcd-wine | `bcd/main` |
| `FEX` | FEX-Emu | https://github.com/ssig33/bcd-fex | `bcd/main` |
| `dxmt` | DXMT | https://github.com/ssig33/bcd-dxmt | `bcd/main` |
| `madeira-dock` | Madeira Dock | https://github.com/ssig33/bcd-dock | `bcd/main` |

  `bcd/main` is BCD's last branch (`wine-12.0-rc2-ios`, `ios-port-2612`, `ios-port`, `main`) plus the changes BCD applied at build time, one commit each. Every submodule commit pinned by this repository since BCD 0.1.573 is reachable from the forks' branches. Older pins (from Madeira's history) are in Madeira's own forks under `willfaust/`.
- Other sources are pinned in `build/pins.txt` (see "Sources"): variant branches of the submodule forks (`bcd/xtajit64`, `bcd/d3d11-src`, `bcd/wine12-pe-*`, …) and forks of Mesa, MoltenVK, SPIRV-Cross, LuaJIT and DXC (https://github.com/ssig33/bcd-mesa, `bcd-moltenvk`, `bcd-spirv-cross`, `bcd-luajit`, `bcd-dxc`).

## Supported devices

- iOS / iPadOS 27 or later, on the iPhones and iPads that support Apple Intelligence: iPhone 15 Pro and 15 Pro Max, every iPhone 16, 17 and 18 model, iPhone Air, iPhone Duo, iPad mini (A17 Pro and newer), iPad Air and iPad Pro (M1 and newer).
- All of them have 8 GB of memory or more, and iOS lets an app use about 6 GB or more with the increased memory limit.
- The app does not check the model: it starts on other devices, unsupported.
- The deployment target of all three targets is 27.0.

## JIT pool

- The pool is 896 MB (`pool`), and its size counts against the memory limit. Only a debugger can make it, below `0x180000000`; the main thread's stack divides that range.
- `pool-split` (on by default) takes a second region above the stack when the first is smaller than the pool: about 880 MB together. `pool-split = 0` keeps one region.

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
- BCD also changed sources at build time with about 270 patch scripts (`tools/patch-*.py`) and patch series. Here each of those changes is a commit in a fork: on `bcd/main` when the shipped build used it, on a variant branch when only one variant DLL did. Make a change as a commit in the fork, then move the pin (the submodule, or the commit in `build/pins.txt`).
- Each submodule fork has a `LICENSE-MADEIRA.md` recording where changes came from.

### Pinned dependencies

- Everything fetched from outside is pinned by SHA-256 and checked during the build (`third-party/*/SHA256SUMS`, `build/madeira-d3d12/deps.sh`, …).
- Apple's Metal Shader Converter is pinned in `build/madeira-d3d12/deps.sh`: the installer package and the macOS and iOS dylibs inside it (currently 4.0 beta 4). The package comes from developer.apple.com (Apple Developer Program). The iOS dylib, `app/Madeira/d3d12/libmetalirconverter.dylib`, is distributed under Apple's agreement and is not committed; place it before building. Moving to a newer converter means updating those hashes (and possibly code, if the API changed); a different converter also invalidates every cached shader.
- Toolchain changes (Xcode, Homebrew's llvm and meson) are absorbed by the build steps or by commits in the forks (for example Xcode 27's Metal atomics and its `ld` refusing `-z`).

### Following upstream DXMT

Upstream was last read up to `f9bff57` (2026-12-14, after v0.81). Taken from it: `f9beaea`, `830eb41`, `e94c312`, `9839e55`.

- Impression: picking fixes is cheap (four fixes: about 3 minutes of build, no surprises); choosing them is the work. Most of upstream is Direct3D 12 and DXIL, which this repository does not use (`madeira-d3d12` does that), so do not merge; read the `d3d11`, `dxmt`, `winemetal` and DXBC `airconv` commits and pick.
- A subject missing from our log does not mean the fix is missing: some are in under another commit. Compare the code.
- Upstream's patches often do not apply (renamed types and enums around the change). Make the same change by hand and keep the author and `(cherry picked from commit … of 3Shain/dxmt)`.
- Put a fix on every branch that builds the file, then update `build/pins.txt`:
  - `bcd/main`: 32-bit games' DLLs, and the iOS side of every game (airconv, winemetal, the 32-bit Direct3D 9 frontend);
  - `bcd/d3d11-src`: 64-bit `d3d11-src.dll` (`src/d3d11`, `src/dxmt`);
  - `bcd/d3d9-x64`: 64-bit `d3d9-dxmt.dll` (`src/dxmt` too).
- 64-bit Direct3D 10/11 games run the seed's DLLs, so a fix in `src/d3d11` or `src/dxmt` reaches them only with `env.MADEIRA_DXMT_FRESH = 1` (or `env.MADEIRA_D3D11_SRC = 1`).
- Upstream is LGPL-2.1-or-later after v0.80: record what was taken in `dxmt/LICENSE-MADEIRA.md`.
- Push the fork's branches before this repository, or the pins cannot be fetched.

### Following Madeira

Upstream (`willfaust/Madeira`) was last read up to `f19336c` (2026-12-24, 0.3.6). BCD had ported v0.2.0 (`5fda6a0`) and later pull requests by hand; `THIRD-PARTY-NOTICES.md` ("Code from Madeira after BCD's fork") records everything taken.

- Pick changes; do not merge. Both sides changed the same files, upstream's Wine is 11.x (ours is 12.0-rc2), and since 0.3.0 upstream publishes large squashed commits, so one commit often holds several unrelated changes: take the part that is wanted.
- Compare the code before porting. A change can already be here under another commit, in a fork's branch or as BCD's own version, and a patch that applies cleanly does not show that it is missing.
- Import one change at a time, one commit each. The message says what the change does and names the Madeira commit with its full hash:
  - upstream's code: keep the author and add `(cherry picked from commit <hash> of willfaust/Madeira)`; when only a part was taken, say which;
  - our own code for the same purpose: our author, and say which commit it follows.
- Changes to FEX-Emu, rpmalloc, DXMT or Wine come from Madeira's forks (`willfaust/*`, now `camhoc/*`). Commit them on every fork branch that builds the file, move the pins, and name the fork's commit too. FEX has two: `bcd/xtajit64` (64-bit) and `bcd/xtajit-wow64` (32-bit). Push the forks before this repository.
- When a change spans ntdll and FEX, import both halves in one commit.
- Many of upstream's checks only look for text in the source; write one that compiles or runs the code instead, and register it in `mk/checks.txt`.
- Give switches read only in a variant branch an entry in `build/tools/gen-config-catalog.py`.
- Record what was taken in `THIRD-PARTY-NOTICES.md` and copy it to `app/Madeira/legal/THIRD-PARTY-NOTICES.md`.

Decided on so far, up to `f19336c`:

| Madeira commit | Decision |
| --- | --- |
| `c84938a`, `3293081`, `d6bd326`, `8d3dbe8` | taken |
| `0a2e6ed` | taken: x18 trampoline placement, FEX's allocator lock; on hold: the swap policy and keeping the 32-bit window |
| `eb0da2e` | taken: images loaded before FEX's trackers, images based just above 4 GB |
| `b0742a7` | taken for 32-bit programs with this fork's own code (`MADEIRA_FEX_SMC_HOST_GRANULE`, off by default); the rest was here |
| `5eda916` | taken: `EpicGamesLauncher.exe` as an Epic game's parent, through BCD Host (`MADEIRA_EPIC_LAUNCHER_PARENT`, on by default) |
| `da5e45d`, `f80b1a6`, `401a927`, `10df6a1`, `1e3d800`, `d2548fe`, `d0cd68c` | not needed: what matters here is present |
| `8b52c18` | not needed: the failure cannot occur here |
| `bf21695` | not taken: not worth its cost |

### Compatibility work

- The main work is finding why a game fails and fixing Wine / FEX / DXMT / the driver layers. Changes land mostly in `app/Madeira`, `build/` (`ntdll-unix`, `win32u-unix`, `wineserver`, `wine12`, …), the forks, and `tests/`.
- Every fix comes with a check: `tests/host/`, run by `make check` (about 640 checks in `mk/checks.txt`). A check compiles or runs production code, runs a tool, inspects a built binary, or validates shipped data. Do not write checks that only look for text in the source, project files, documents or lists, or that test a copy of the code written in the test.
- Per-game settings are in two lists, fetched by the app from `raw.githubusercontent.com/ssig33/bcd-games/main/recommended/` (`app/Madeira/GameRecommendationsSource.swift`, `app/Madeira/BCDCompatibilityLive.swift`). Pushing a list to `main` publishes it:
  - Recommended settings, `recommended/recommendations.json`: environment variables and switches per game, sometimes limited to a build range (`minBuild`). With every change, raise the file's `version` and the changed rule's `version`.
  - Compatibility list, `recommended/compatibility.json` (`tools/prepare-compatibility.py`, `tools/audit-compatibility-inbox.py`): user reports, reviewed. With every change, raise `revision`.

### Release machinery (not continued)

- BCD built every release with a GitHub workflow (an unsigned IPA and `BCD-source.tar.xz` for GitHub Releases), published an AltStore / SideStore source hourly, and signed over-the-air builds. The workflows and the tools for this are not in this repository.
- `docs/local-build/BUILD-NUMBER` still gives the build number the app and the logs show.

## What broke when `thebcd69` disappeared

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

The build is `make` (`Makefile`). Every step and check runs on the Mac; nothing depends on GitHub Actions.

```sh
git clone --recursive https://github.com/ssig33/bcd-games.git
cd bcd-games
make build TEAM_ID=<team> BUNDLE_ID=<bundle id> MSC_PKG="<path>/Metal Shader Converter 4.0 beta 4.pkg"
make install TEAM_ID=<team> BUNDLE_ID=<bundle id> DEVICE=<udid or name>
make check
```

- `make build`: the build steps whose inputs changed, then the signed archive (`build/out/Madeira.xcarchive`) and `build/out/BCD.ipa`. `MSC_PKG` is needed only while `app/Madeira/d3d12/libmetalirconverter.dylib` is missing.
- `make install`: `make build`, then `xcrun devicectl device install app` on `DEVICE`. It fails while the device is locked.
- `make check`: the checks (`CHECK=<name substring>` runs only those). About 5 minutes with 8 jobs.
- `make steps` (the steps without signing), `make list` (each step and why it would run), `make sources` (all worktrees of `build/pins.txt`), `make pristine` (the submodules back at their pins), `make clean` (the steps' state, logs and output).
- `REDO=<step,...>` runs steps again; `ONLY=<step,...>` runs only those.

### Prerequisites

- Xcode (checked with 27.3), an Apple Development certificate, and the device registered in the team.
- Homebrew, `uv` and `rustup`. The first step installs the Homebrew formulae it needs (bison, llvm, lld, llvm@22, ninja, meson, cabextract, msitools), llvm-mingw 20260421 under `toolchains/`, the Metal toolchain and Rust's iOS target; a pip cmake for FEX's mingw builds is made in `build/obj/cmake-venv`.
- For `make check`: a running Docker on arm64 that also runs `linux/amd64` images (Colima does) and shares the repository's folder.
- Apple's "Metal Shader Converter 4.0 beta 4.pkg" (developer.apple.com, Apple Developer Program), given as `MSC_PKG` the first time. The step checks the library against the hashes in `build/madeira-d3d12/deps.sh`.

### Steps

- `mk/run.py` runs `mk/steps/NNNN-<name>.sh` in order with `bash -e`, after `mk/env.sh`. Each step's header declares `# inputs:` (paths, `sub:<submodule>`, `pin:<name>`, `env:<VAR>`, `cmd:<command>`), `# outputs:`, `# failure: warn` (the build goes on without that part), `# resets: later` and `# runs: always` (the checks of what the steps made, `8800-verify`).
- A step runs when its key (the step, `mk/env.sh` and its inputs) changed, when an output is missing or changed, or when asked with `REDO`. Steps do not depend on each other: a step that reads what an earlier step made lists that step's sources among its own inputs. Keys and output hashes are in `build/stamps/`, logs in `build/logs/<step>.log`.
- Build directories persist (`build/obj/<name>` and the projects' own build directories), so a rebuild after a change is incremental.
- `mk/archive.sh` signs and packages; `mk/install.sh` installs. The MemoryHost extension's bundle ID is `$(MADEIRA_BUNDLE_IDENTIFIER).MemoryHost`, so `BUNDLE_ID` is enough for all three targets. An old wildcard provisioning profile that does not include the device makes the install fail with `0xe8008012`; move it out of `~/Library/Developer/Xcode/UserData/Provisioning Profiles/` and build again.

### Sources

- The submodules are built as checked out. Steps never change them.
- `build/pins.txt` lists the other sources: `<name> <repository> <commit>`, where the repository is a submodule path (a variant branch of that fork) or a URL. `tools/src.sh <name>` makes the worktree `build/src/<name>` at that commit (URL repositories are cached in `~/.cache/bcd/git`, shallow). A step names its sources as `pin:<name>` inputs.
- To change a variant: commit on the fork's branch, push it, and put the new commit in `build/pins.txt`.

### Checks

- `mk/checks.txt` holds the checks, one `## <name>` block of shell commands each. `mk/check.py` runs them in parallel after `mk/env.sh` (logs in `build/logs/check/NNN.log`).
- `mk/check-tools.sh` runs first and makes what the checks need besides the build: ffmpeg, LLVM 15 and dxc for the Mac, winedump, the Wine Mono archive, and two Docker images. `bcd-host-wine` (`tests/host/wine`) is Wine for arm64 Linux with FEX and runs x86-64 and ARM64EC Windows code (`tests/host/host_wine.py`); `bcd-host-amd64` (`tests/host/amd64`) is x86-64 Linux.
- Some checks need the archived app (`make build` first). Tests that read sources read the submodules and the worktrees in `build/src`.

### Prebuilt seed

`app/Madeira/{arm64ec,aarch64,i386}-windows` and `app/Madeira/nls` are not tracked. The first step (`tools/fetch-prebuilt-seed.sh`) empties them and unpacks the archive pinned in `build/prebuilt-seed.txt` (URL and SHA-256; cached in `~/.cache/bcd-prebuilt`); later steps write their output there. The seed holds only what the build does not produce: the default DXMT set (`d3d9`, `d3d10core`, `d3d11`, `dxgi`, `winemetal`; `MADEIRA_DXMT_FRESH = 1` selects the ones built from the dxmt submodule), the test programs, `tftrace-x64.dll` and `wineios.drv`.

To change a file the build does not produce (for example after rebuilding the test programs with `tools/build-dx-tests.sh`), make a new seed instead of committing binaries: pack those files into `madeira-windows-seed-N.tar.xz`, publish it as a release asset of https://github.com/ssig33/bcd-prebuilt, and update `build/prebuilt-seed.txt`.

### Known issues

- `check-midi-synth` sometimes fails on macOS: the memory measured after closing the synthesizer does not go down.
- After an Xcode or Homebrew meson update, build directories made with the old SDK or meson can fail; delete them so they are recreated (for example `build/mesa-ios/obj`, `wine/build-arm64ec`, `wine/build-i386`, `FEX/build-arm64ec`, `FEX/build-wow64`, `dxmt/build-pe-i386`, the worktrees' build directories).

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

- Wine's `dlls/windows.gaming.input` (`provider.c`, `main.c`), commit `6f9e8e884d6` on the wine fork's `bcd/main`; built with the other Wine 12 PE DLLs.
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
