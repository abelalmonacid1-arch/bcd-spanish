#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Night round 2026-11-11 (A1 S7, A2 S7; SQDE4K, T12JFC, AT5CSS): which Valve client build is in the prefix (SteamRuntimeFiles.clientStatus), the set
of builds the Dock host supports, and the rename-aside of an unsupported client ("Replace client components"). SteamRuntime.swift compiled on the
host with a stub for the log and the Wine session checks; nothing is downloaded and no Wine runs.
"""
from pathlib import Path
import hashlib, os, re, shutil, subprocess, sys, tempfile
root = Path(__file__).resolve().parents[2]
SWIFTC = os.environ.get('SWIFTC') or shutil.which('swiftc') or str(Path.home() / '.local/share/swiftly/bin/swiftc')
app = root / 'app/Madeira'
runtime = (app / 'SteamRuntime.swift').read_text()
ok = True


def check(what, cond, detail=""):
    global ok
    print(("ok   " if cond else "FAIL ") + what + (("\n     " + str(detail)[:1500]) if (detail and not cond) else ""))
    ok = ok and bool(cond)


# Round 660 (M139, owner 2026-11-15): the supported set is the client DLLs of the builds BCD can install (January 2026, the default, and
# September 2026, chosen in Settings > BCD Dock). 2026-11-21: November 2026 (Valve's current client) is the third.
builds = re.findall(r'static let (january|september|november) = Build\(id: (\d+), title: "([^"]+)"', runtime)
clients = re.findall(r'\], clientSHA256: "([0-9a-f]{64})"\)', runtime)
check("three client builds are read from SteamRuntime.swift, each with its client DLL", len(builds) == 3 and len(clients) == 3, (builds, clients))
layouts = next((d / 'src/client_layout.c' for d in (root / 'madeira-dock', Path.home() / 'madeira-bcd/madeira-dock') if (d / 'src/client_layout.c').is_file()), None)
if layouts:
    table = re.findall(r'"([0-9a-f]{64})",\s*(\d+),([^}]+)\}', layouts.read_text())   # every entry: its DLL, its adapter number, its numbers
    # each build's id in Settings is the host's adapter number for the same DLL (the report's session-client-adapter)
    check("each build's id is the host's adapter number for the same client DLL",
          {t[0]: t[1] for t in table} == {c: b[1] for c, b in zip(clients, builds)}, [t[:2] for t in table])
    rows = {t[1]: [int(x, 0) for x in re.findall(r'\b(?:0x[0-9a-f]+|\d+)\b', t[2])] for t in table}
    check("every row is 34 method addresses and the four slots that differ between builds", all(len(r) == 38 for r in rows.values()),
          {k: len(v) for k, v in rows.items()})
else:
    print("skip: the Dock source is not at hand (madeira-dock submodule)")

main = r'''
import Foundation
let fm = FileManager.default
let drive = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
defer { try? fm.removeItem(at: drive) }
let root = drive.appendingPathComponent(SteamRuntimeFiles.relativeRoot)
try fm.createDirectory(at: root, withIntermediateDirectories: true)
assert(SteamRuntimeFiles.clientStatus(drive: drive) == .missing)
let dll = root.appendingPathComponent("steamclient64.dll")
var big = Data(); for i in 0..<(3 << 20) { big.append(UInt8(truncatingIfNeeded: i &* 31 &+ (i >> 8))) }   // 3 MB: read in pieces
try big.write(to: dll)
let sha = CommandLine.arguments[1]
guard case .unsupported(let got) = SteamRuntimeFiles.clientStatus(drive: drive) else { fatalError("a client outside the set must be unsupported") }
assert(got == sha, "sha \(got) vs \(sha)")
assert(SteamRuntimeFiles.clientStatus(drive: drive, supported: [sha]) == .supported)
assert(SteamRuntimeFiles.clientStatus(drive: drive, supported: SteamRuntimeFiles.supportedClientSHA256) == .unsupported(sha: sha))
assert(SteamRuntimeFiles.supportedClientSHA256.count == 3 && SteamRuntimeFiles.supportedClientSHA256.contains(SteamRuntimeFiles.clientSHA256))
// Round 660 (M139): January 2026 unless Settings chose September 2026; 2026-11-21: or November 2026. The builds' DLLs map back to them.
UserDefaults.standard.removeObject(forKey: SteamRuntimeFiles.buildKey)
assert(SteamRuntimeFiles.selected == SteamRuntimeFiles.january && SteamRuntimeFiles.packages.count == 3
       && SteamRuntimeFiles.clientSHA256 == SteamRuntimeFiles.january.clientSHA256)
UserDefaults.standard.set(202609, forKey: SteamRuntimeFiles.buildKey)
assert(SteamRuntimeFiles.selected == SteamRuntimeFiles.september && SteamRuntimeFiles.packages.count == 2
       && SteamRuntimeFiles.clientSHA256 == SteamRuntimeFiles.september.clientSHA256)
UserDefaults.standard.set(202611, forKey: SteamRuntimeFiles.buildKey)
assert(SteamRuntimeFiles.selected == SteamRuntimeFiles.november && SteamRuntimeFiles.packages.count == 2
       && SteamRuntimeFiles.clientSHA256 == SteamRuntimeFiles.november.clientSHA256
       && SteamRuntimeFiles.clientSHA256 == "669fa08e259277fbf5a1dfe15ce88afe734e89151194304b44d92f418dcc985b")
assert(SteamRuntimeFiles.november.packages.map(\.bytes) == [64_658_652, 2_696_423]
       && SteamRuntimeFiles.november.packages.allSatisfy { $0.bytes <= 64 * 1024 * 1024 }, "each package fits the ZIP reader's 64 MiB")
for other in [1, 202610, 202612, 202501, -202611, 0] {
    UserDefaults.standard.set(other, forKey: SteamRuntimeFiles.buildKey)
    assert(SteamRuntimeFiles.selected == SteamRuntimeFiles.january, "any other value (\(other)) is January")
}
UserDefaults.standard.removeObject(forKey: SteamRuntimeFiles.buildKey)
assert(SteamRuntimeFiles.build(sha: SteamRuntimeFiles.january.clientSHA256) == SteamRuntimeFiles.january
       && SteamRuntimeFiles.build(sha: SteamRuntimeFiles.september.clientSHA256) == SteamRuntimeFiles.september
       && SteamRuntimeFiles.build(sha: SteamRuntimeFiles.november.clientSHA256) == SteamRuntimeFiles.november && SteamRuntimeFiles.build(sha: sha) == nil)
// the installed build is read from the client DLL's own hash: a folder holding a file with November's hash would be November (no such
// file can be made here; the three hashes are distinct and none is this test file's)
assert(Set(SteamRuntimeFiles.builds.map(\.clientSHA256)).count == 3 && !SteamRuntimeFiles.supportedClientSHA256.contains(sha))
assert(SteamRuntimeFiles.installedBuild(drive: drive) == nil, "an unsupported client is no build")
let words = SteamRuntimeFiles.unsupportedClientWords(sha: sha)
assert(words.contains(String(sha.prefix(12))) && words.contains("Replace client components") && words.contains("Settings"))
// the rename: the folder moves, nothing is deleted, steamapps follows into the new client folder
try fm.createDirectory(at: root.appendingPathComponent("steamapps/common/Game"), withIntermediateDirectories: true)
try Data("manifest".utf8).write(to: root.appendingPathComponent("steamapps/appmanifest_1.acf"))
let aside = try SteamRuntimeFiles.moveClientAside(root: root, sha: sha)
assert(aside.lastPathComponent == "Steam.unsupported-" + sha.prefix(12) && !fm.fileExists(atPath: root.path))
assert(fm.fileExists(atPath: aside.appendingPathComponent("steamclient64.dll").path) && fm.fileExists(atPath: aside.appendingPathComponent("steamapps/appmanifest_1.acf").path))
try fm.createDirectory(at: root, withIntermediateDirectories: true)
try Data("new".utf8).write(to: root.appendingPathComponent("steam.exe"))
assert(SteamRuntimeFiles.moveSteamapps(from: aside, into: root))
assert(fm.fileExists(atPath: root.appendingPathComponent("steamapps/appmanifest_1.acf").path) && !fm.fileExists(atPath: aside.appendingPathComponent("steamapps").path))
assert(!SteamRuntimeFiles.moveSteamapps(from: aside, into: root), "nothing to move twice")
// a second unsupported folder of the same build gets a number and the first is kept
let second = try SteamRuntimeFiles.moveClientAside(root: root, sha: sha)
assert(second.lastPathComponent == "Steam.unsupported-\(sha.prefix(12))-2" && fm.fileExists(atPath: aside.path) && fm.fileExists(atPath: second.appendingPathComponent("steam.exe").path))
// steamapps is never moved over one that is there
let again = drive.appendingPathComponent("Program Files (x86)/Steam")
try fm.createDirectory(at: again.appendingPathComponent("steamapps"), withIntermediateDirectories: true)
try fm.createDirectory(at: second.appendingPathComponent("steamapps"), withIntermediateDirectories: true)
assert(!SteamRuntimeFiles.moveSteamapps(from: second, into: again))
// Round 660 (M139): a supported build that makes way for the other one is "Steam.<id>-<sha12>"; the player's folders move along, never over
// one that is there.
let third = try SteamRuntimeFiles.moveClientAside(root: again, sha: sha, label: "202601")
assert(third.lastPathComponent == "Steam.202601-" + sha.prefix(12) && !fm.fileExists(atPath: again.path))
// 2026-11-21: the same rename for a change away from the November 2026 client (its folder is named by its build, like the others)
try fm.createDirectory(at: again, withIntermediateDirectories: true)
let fourth = try SteamRuntimeFiles.moveClientAside(root: again, sha: SteamRuntimeFiles.november.clientSHA256, label: String(SteamRuntimeFiles.november.id))
assert(fourth.lastPathComponent == "Steam.202611-669fa08e2592" && !fm.fileExists(atPath: again.path) && fm.fileExists(atPath: third.path))
for folder in ["userdata/123/730", "config", "depotcache"] {
    try fm.createDirectory(at: third.appendingPathComponent(folder), withIntermediateDirectories: true)
}
try Data("cloud".utf8).write(to: third.appendingPathComponent("userdata/123/730/remote.vdf"))
try fm.createDirectory(at: again.appendingPathComponent("config"), withIntermediateDirectories: true)   // the new client made its own config already
assert(SteamRuntimeFiles.moveFolder("steamapps", from: third, into: again), "steamapps moves")
assert(SteamRuntimeFiles.moveFolder("userdata", from: third, into: again)
       && fm.fileExists(atPath: again.appendingPathComponent("userdata/123/730/remote.vdf").path), "userdata moves with its files")
assert(!SteamRuntimeFiles.moveFolder("config", from: third, into: again) && fm.fileExists(atPath: third.appendingPathComponent("config").path),
       "config is never moved over the new client's own")
assert(SteamRuntimeFiles.moveFolder("depotcache", from: third, into: again))
print("PASS: clientStatus, the supported set, the rename aside and the steamapps move")
'''
with tempfile.TemporaryDirectory(prefix='madeira-client-status-') as tmp:
    tmp = Path(tmp)
    (tmp / 'module.modulemap').write_text('module zlib [system] { header "/usr/include/zlib.h" export * link "z" }' if Path('/usr/include/zlib.h').exists() else '')
    (tmp / 'stubs.swift').write_text('func wine_process_is_running() -> Int32 { 0 }\nfunc wineserver_is_running() -> Int32 { 0 }\n'
                                     'func madeira_seed_prefix_if_needed(_ path: UnsafePointer<CChar>?) {}\n'
                                     'enum SteamLog { static func event(_ m: String) {} }\n')
    (tmp / 'main.swift').write_text(main)
    # the test file is the same 3 MB pattern as main.swift writes
    data = bytearray()
    for i in range(3 << 20):
        data.append(((i * 31) + (i >> 8)) & 0xff)
    sha = hashlib.sha256(bytes(data)).hexdigest()
    exe = tmp / 'check'
    b = subprocess.run([SWIFTC, '-I', str(tmp), str(app / 'SteamRuntime.swift'), str(tmp / 'stubs.swift'), str(tmp / 'main.swift'), '-o', str(exe)],
                       capture_output=True, text=True)
    check("SteamRuntime.swift compiles on the host with the client check", b.returncode == 0, b.stderr[-2500:])
    if b.returncode == 0:
        r = subprocess.run([str(exe), sha], capture_output=True, text=True)
        check("clientStatus, the supported set, the rename aside and the steamapps move", r.returncode == 0 and "PASS" in r.stdout, r.stdout + r.stderr)

view = (app / 'BCDDock.swift').read_text()
# 2026-11-21: three builds. Settings lists exactly the builds SteamRuntime.swift installs, by the same ids and titles, oldest first.
listed = re.findall(r'^\s*\((\d{6}), "([^"]+)", "([^"]+)",\s*$', view[view.index('static let builds: ['):view.index('static func build(_ id: Int)')], re.M)
check("Settings lists the builds SteamRuntime.swift installs, by id and title, oldest first",
      [(i, t) for i, t, _ in listed] == [(b[1], b[2]) for b in builds] and len(listed) == 3, listed)
print("PASS: Dock client status" if ok else "FAILED: Dock client status")
sys.exit(0 if ok else 1)
