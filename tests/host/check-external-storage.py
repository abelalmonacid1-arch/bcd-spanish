#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Madeira Converter Exception: see LICENSE-EXCEPTION.md
# Adapted by BCD (build 635) from upstream Madeira's tests/host/check-external-storage.py: BCD's own cases
# (the earlier External SSD folder, its games' move) beside Madeira's native harness.
# Copyright 2026 thebcd69 (BCD) for the adaptation.
# Portions copyright 2026 intraducine and David Brookes: code taken from https://github.com/willfaust/Madeira (pull request #464)
# under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.
"""External drives (Settings › Storage › External drives; ExternalDrives.swift and ExternalStorage.swift, from Madeira #464).

Compiles (macOS with swift; --require-swift makes it mandatory) production code against temporary folders
under AddressSanitizer: Madeira's guards (registrations, mappings, identity markers, paths, libraryfolders.vdf, install
targets, uninstall), BCD's legacy decision (legacyPlan) and the library's move of the earlier folder's games (rebaseExternal).
Host checks do not prove a physical drive.
Run: python3 tests/host/check-external-storage.py [--require-swift]
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
app = root / "app/Madeira"
ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()

failed = []


def check(what, ok):
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        failed.append(what)


def read(path):
    return (root / path).read_text(encoding="utf-8")


def slice_(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i)]


drives = read("app/Madeira/ExternalDrives.swift")
library = read("app/Madeira/Library.swift")

# ---------------------------------------------------------------- production code against temporary folders

native_main = r'''
var failures = 0
func check(_ ok: Bool, _ label: String) {
    print((ok ? "PASS: " : "FAIL: ") + label)
    if !ok { failures += 1 }
}
func rejects(_ label: String, _ body: () throws -> Void) {
    do { try body(); check(false, label) } catch { check(true, label) }
}
let fm = FileManager.default
let tmp = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
try fm.createDirectory(at: tmp, withIntermediateDirectories: true)
defer { try? fm.removeItem(at: tmp) }
let root = tmp.appendingPathComponent("ssd")
let other = tmp.appendingPathComponent("other")
let registration = ExternalFolder(name: "SSD", letter: "e", bookmark: Data([1]))
try RegistrationFixture.validate([registration])
var second = ExternalFolder(name: "Other", letter: "f", bookmark: Data([2]))
try RegistrationFixture.validate([registration, second])
check(true, "valid legacy registrations remain readable without a marker")
second.name = "ssd"
rejects("duplicate folder names are rejected") { try RegistrationFixture.validate([registration, second]) }
second.name = "Other"; second.letter = "e"
rejects("duplicate drive letters are rejected") { try RegistrationFixture.validate([registration, second]) }
second.letter = "c"
rejects("the internal drive letter cannot be registered") { try RegistrationFixture.validate([second]) }
second.letter = "f"; second.name = "../outside"
rejects("a registration name cannot escape its mapping") { try RegistrationFixture.validate([second]) }
second.name = "Other"; second.libraryID = "bad-id"
rejects("a malformed folder identity is rejected") { try RegistrationFixture.validate([second]) }
second.libraryID = nil; second.bookmark = Data()
rejects("an empty bookmark is rejected") { try RegistrationFixture.validate([second]) }
try fm.createDirectory(at: root, withIntermediateDirectories: true)
try fm.createDirectory(at: other, withIntermediateDirectories: true)
let link = tmp.appendingPathComponent("e:")
try fm.createDirectory(at: link, withIntermediateDirectories: true)
let keep = link.appendingPathComponent("keep.txt")
try Data("keep".utf8).write(to: keep)
rejects("a real mapping directory is kept") { try ExternalStorageMapping.replace(link, root: root, owned: true) }
check(fm.fileExists(atPath: keep.path), "mapping collision preserves directory contents")
try fm.removeItem(at: link)
try Data("keep".utf8).write(to: link)
rejects("a real mapping file is kept") { try ExternalStorageMapping.replace(link, root: root, owned: true) }
check(try String(contentsOf: link, encoding: .utf8) == "keep", "mapping collision preserves file bytes")
try fm.removeItem(at: link)
try fm.createSymbolicLink(at: link, withDestinationURL: other)
rejects("new registration cannot replace a foreign link") { try ExternalStorageMapping.replace(link, root: root, owned: false) }
check(try fm.destinationOfSymbolicLink(atPath: link.path) == other.path, "foreign link target is unchanged")
try ExternalStorageMapping.replace(link, root: root, owned: true)
check(try fm.destinationOfSymbolicLink(atPath: link.path) == root.path, "an owned mapping can be refreshed")
try fm.removeItem(at: link)
try fm.createSymbolicLink(at: link, withDestinationURL: tmp.appendingPathComponent("missing"))
rejects("new registration cannot replace a dangling link") { try ExternalStorageMapping.replace(link, root: root, owned: false) }

let id = try ExternalStorageIdentity.register(root: root)
try ExternalStorageIdentity.verify(id, root: root)
check(try ExternalStorageIdentity.register(root: root) == id, "repeat registration keeps the folder identity")
rejects("another identity cannot use the folder") { try ExternalStorageIdentity.verify(UUID().uuidString, root: root) }
let marker = root.appendingPathComponent(ExternalStorageIdentity.marker)
try Data("invalid".utf8).write(to: marker)
rejects("a bad marker is not overwritten") { _ = try ExternalStorageIdentity.register(root: root) }
check(try String(contentsOf: marker, encoding: .utf8) == "invalid", "bad marker bytes are kept")
try fm.removeItem(at: marker)
rejects("a missing marker does not prove the drive identity") { try ExternalStorageIdentity.verify(id, root: root) }
try fm.createSymbolicLink(at: marker, withDestinationURL: other.appendingPathComponent("missing"))
rejects("a dangling marker is rejected") { _ = try ExternalStorageIdentity.register(root: root) }

for path in ["../outside", "/absolute", "a/../../outside", "a//b", "C:/other", "a/./b", "a\u{0}b"] {
    rejects("unsafe path rejected: \(path.debugDescription)") { _ = try ExternalStoragePath.native(path, root: root) }
}
try fm.createSymbolicLink(at: root.appendingPathComponent("escape"), withDestinationURL: other)
rejects("a nested link cannot reach an outside file") { _ = try ExternalStoragePath.native("escape/new/save.dat", root: root) }
try fm.createSymbolicLink(at: root.appendingPathComponent("dangling"), withDestinationURL: other.appendingPathComponent("missing"))
rejects("a dangling ancestor cannot create an outside file") { _ = try ExternalStoragePath.native("dangling/new/save.dat", root: root) }
check(try ExternalStoragePath.native("SteamLibrary/steamapps", root: root).path == root.appendingPathComponent("SteamLibrary/steamapps").path,
      "a normal missing destination can be created")

let old = Data(#"""
"LibraryFolders" {
    "TimeNextStatsReport" "123"
    "0" { "path" "C:\\Steam" "label" "A \"quoted\" label" "apps" { "9000" "42" } }
    "2" "D:\\OldLibrary"
}
"OtherMetadata" "keep"
"""#.utf8)
let paths = ["External/SSD/SteamLibrary", "external/ssd/steamlibrary"]
let updated = try ExternalSteamLibraries.add(paths: paths, to: old)
var parser = try SteamKeyValues(updated)
let value = try parser.read()
let folders = value["libraryfolders"]!
check(folders.fields.count == 4, "one external library is added, without a case duplicate")
check(folders["0"]?["apps"]?["9000"]?.string == "42" && folders["0"]?["label"]?.string == "A \"quoted\" label",
      "library update keeps app data and escaped labels")
check(folders["2"]?.string == "D:\\OldLibrary" && value["othermetadata"]?.string == "keep",
      "legacy paths and unrelated metadata are kept")
check(try ExternalSteamLibraries.add(paths: paths, to: updated) == updated, "repeat updates do not duplicate paths")
for bad in ["\"libraryfolders\" {", "\"libraryfolders\" \"bad\"", "\"unrelated\" \"x\""] {
    rejects("invalid library metadata is not replaced") { _ = try ExternalSteamLibraries.add(paths: paths, to: Data(bad.utf8)) }
}
check(ExternalInstallTarget.select(existing: "SSD-A", installed: "SSD-B", requested: "SSD-C", fallback: "internal") == "SSD-A",
      "a paused install keeps its first destination")
check(ExternalInstallTarget.select(existing: nil, installed: "SSD-B", requested: "SSD-C", fallback: "internal") == "SSD-B",
      "a repair keeps the installed game's destination")
check(ExternalInstallTarget.select(existing: nil, installed: nil, requested: "SSD-C", fallback: "internal") == "SSD-C",
      "a new install uses the selected destination")
check(ExternalInstallTarget.select(existing: nil, installed: nil, requested: nil, fallback: "offline-SSD") == "offline-SSD",
      "a disconnected default does not fall back to internal storage")
check(SteamInstallPaths.isManaged(library: "External/SSD/SteamLibrary/steamapps") && SteamInstallPaths.isManaged(library: SteamInstallPaths.libraryRelative)
      && !SteamInstallPaths.isManaged(library: "External/../steamapps") && !SteamInstallPaths.isManaged(library: "Games/SteamLibrary/steamapps"),
      "BCD manages its own library and the drives' steamapps folders only")

let apps = tmp.appendingPathComponent("steamapps")
try fm.createDirectory(at: apps.appendingPathComponent("common/Game"), withIntermediateDirectories: true)
let manifest = apps.appendingPathComponent("appmanifest_9000.acf")
try Data("record".utf8).write(to: manifest)
try fm.createSymbolicLink(at: apps.appendingPathComponent("downloading"), withDestinationURL: other)
rejects("uninstall refuses a linked journal directory") { try SteamInstallFiles.delete(appID: 9000, folderName: "Game", steamApps: apps) }
check(fm.fileExists(atPath: manifest.path) && fm.fileExists(atPath: apps.appendingPathComponent("common/Game").path),
      "failed uninstall keeps the install record and payload")
try fm.removeItem(at: apps.appendingPathComponent("downloading"))
try SteamInstallFiles.delete(appID: 9000, folderName: "Game", steamApps: apps)
check(!fm.fileExists(atPath: manifest.path) && !fm.fileExists(atPath: apps.appendingPathComponent("common/Game").path),
      "successful uninstall removes payload and record")
rejects("uninstall rejects an unavailable library") { try SteamInstallFiles.delete(appID: 9000, folderName: "Game", steamApps: tmp.appendingPathComponent("offline")) }
rejects("uninstall rejects a folder traversal") { try SteamInstallFiles.delete(appID: 9000, folderName: "../other", steamApps: apps) }

// BCD: the earlier External SSD folder (migrateLegacyFolder's decision).
let ours = LegacyFixture.legacyPlan(linkDestination: "/private/var/mobile/SSD/Games", savedPath: "/private/var/mobile/SSD/Games")
check(ours.removeLink && ours.moveGames && ours.register, "BCD's own link goes, its games move, the folder is registered")
let none = LegacyFixture.legacyPlan(linkDestination: nil, savedPath: "/private/var/mobile/SSD/Games")
check(!none.removeLink && !none.moveGames && none.register, "no link (nothing, or the player's real C:\\External): nothing on this device changes")
let foreign = LegacyFixture.legacyPlan(linkDestination: "/somewhere/else", savedPath: "/private/var/mobile/SSD/Games")
check(!foreign.removeLink && !foreign.moveGames && !foreign.register, "a link BCD did not make is left alone")
let unsaved = LegacyFixture.legacyPlan(linkDestination: "/private/var/mobile/SSD/Games", savedPath: nil)
check(!unsaved.removeLink && !unsaved.moveGames, "without the saved path no link counts as BCD's")
check(ExternalFolderName.folderName(URL(fileURLWithPath: "/x/My: SSD*?")) == "My SSD", "a folder's name loses the characters Windows refuses")

// BCD: the library's games of the earlier folder (LibraryModel.legacyExternalEntries, rebaseExternal).
let library = LibraryFixture()
library.entries = [
    LibraryEntry(relativePath: "External/Game/game.exe", workingDirectory: "C:\\External\\Game\\bin"),
    LibraryEntry(relativePath: "external/Other/other.exe"),
    LibraryEntry(relativePath: "Games/Local/local.exe", workingDirectory: "C:\\Games\\Local"),
    LibraryEntry(relativePath: "windows/system32/explorer.exe", desktop: true),
    LibraryEntry(relativePath: "External/Game/Game/inner.exe"),
]
let moves = library.legacyExternalEntries()
check(moves.count == 3, "the earlier folder's three games are listed before anything changes")
check(library.rebaseExternal(moves, to: "Game") == 3, "three games of the earlier folder move")
check(library.entries[0].relativePath == "External/Game/Game/game.exe" && library.entries[0].workingDirectory == "C:\\External\\Game\\Game\\bin",
      "a game and its working folder move under the drive's name")
check(library.entries[1].relativePath == "External/Game/Other/other.exe", "a path spelled in another case moves too")
check(library.entries[4].relativePath == "External/Game/Game/Game/inner.exe", "a game in a folder named like the drive moves once, like the others")
check(library.entries[2].relativePath == "Games/Local/local.exe" && library.entries[2].workingDirectory == "C:\\Games\\Local",
      "a game on this device is left alone")
check(library.entries[3].relativePath == "windows/system32/explorer.exe", "the desktop entry is left alone")
check(BCDGameRekey.carried.count == 3 && BCDGameRekey.carried[0] == ("C:\\External\\Game\\game.exe", "C:\\External\\Game\\Game\\game.exe"),
      "each moved game's settings follow it, from its old Windows path to its new one")
check(library.rebaseExternal(moves, to: "Game") == 0 && library.entries[0].relativePath == "External/Game/Game/game.exe"
      && library.entries[4].relativePath == "External/Game/Game/Game/inner.exe", "a second run (an interrupted start) moves nothing twice")
library.readOnly = true
check(library.rebaseExternal(library.legacyExternalEntries(), to: "Again") == nil, "a library that cannot be written reports it (the moves are tried again)")

// BCD: GameMover.copyVerifyDelete (relative paths across symlinked roots like /var vs /private/var).
let moveRealBase = tmp.appendingPathComponent("real-src")
let moveAliasBase = tmp.appendingPathComponent("s")
try fm.createDirectory(at: moveRealBase.appendingPathComponent("MyGame/sub"), withIntermediateDirectories: true)
try fm.createSymbolicLink(at: moveAliasBase, withDestinationURL: moveRealBase)
let srcViaAlias = moveAliasBase.appendingPathComponent("MyGame")
let srcSingleFile = moveAliasBase.appendingPathComponent("manifest.acf")
let nestedData = Data("hello world".utf8)
let manifestData = Data("acf-bytes".utf8)
try nestedData.write(to: moveRealBase.appendingPathComponent("MyGame/sub/game.exe"))
try manifestData.write(to: moveRealBase.appendingPathComponent("manifest.acf"))
let moveDestBase = tmp.appendingPathComponent("dest-drive")
let destGame = moveDestBase.appendingPathComponent("MyGame")
let destManifest = moveDestBase.appendingPathComponent("manifest.acf")
try GameMoverFixture.copyVerifyDelete([(from: srcViaAlias, to: destGame), (from: srcSingleFile, to: destManifest)]) { _ in }
let gotNested = try Data(contentsOf: destGame.appendingPathComponent("sub/game.exe"))
let gotManifest = try Data(contentsOf: destManifest)
check(gotNested == nestedData && gotManifest == manifestData,
      "GameMover copies nested folders and manifest files across symlinked root aliases")
check(!fm.fileExists(atPath: moveRealBase.appendingPathComponent("MyGame").path)
      && !fm.fileExists(atPath: moveRealBase.appendingPathComponent("manifest.acf").path),
      "GameMover removes originals after verified copy")

let badSymSrc = tmp.appendingPathComponent("bad-sym-src")
try fm.createDirectory(at: badSymSrc, withIntermediateDirectories: true)
try Data("ok".utf8).write(to: badSymSrc.appendingPathComponent("ok.bin"))
try fm.createSymbolicLink(at: badSymSrc.appendingPathComponent("link"), withDestinationURL: other)
let badSymDest = tmp.appendingPathComponent("bad-sym-dest")
rejects("GameMover refuses folders containing symlinks without deleting source") {
    try GameMoverFixture.copyVerifyDelete([(from: badSymSrc, to: badSymDest)]) { _ in }
}
check(!fm.fileExists(atPath: badSymDest.path) && fm.fileExists(atPath: badSymSrc.appendingPathComponent("ok.bin").path),
      "failed GameMover move cleans destination and preserves source")
exit(failures == 0 ? 0 : 1)
'''

folder = slice_(drives, "struct ExternalFolder:", "final class ExternalDrives:")
validate = slice_(drives, "    private static func validate(", "\n    private func save(").replace("private static func", "static func", 1)
legacy = slice_(drives, "    struct LegacyPlan: Equatable {", "\n    @MainActor private func migrateLegacyFolder() {")
name = slice_(drives, "    static func folderName(_ url: URL) -> String {", "\n    private func uniqueName(")
mover_copy = slice_(drives, "    /// Copies one file in 8 MB pieces", "\n}\n\nextension URL {")
mover_copy = mover_copy.replace("nonisolated private static func", "static func")
rebase = slice_(library, "    func legacyExternalEntries() -> [String: String] {", "\n    @discardableResult\n    private func persist(")
fixtures = (
    "import Foundation\n" + folder
    + "\nenum RegistrationFixture {\n" + validate + "\n}\n"
    + "enum LegacyFixture {\n" + legacy + "\n}\n"
    + "enum ExternalFolderName {\n" + name + "\n}\n"
    + "private extension URL { var fileSystemType: String? { nil }; var freeSpace: Int64? { nil } }\n"
    + "private enum LogStore { enum shared { static func log(_ s: String) {} } }\n"
    + "enum GameMoverFixture {\n    struct Failure: LocalizedError { let errorDescription: String? }\n"
    + mover_copy + "\n}\n"
    + "struct LibraryEntry { var id = UUID(); var relativePath: String; var workingDirectory: String? = nil; var desktop: Bool? = nil\n"
    + "    var windowsPath: String { \"C:\\\\\" + relativePath.replacingOccurrences(of: \"/\", with: \"\\\\\") } }\n"
    + "enum BCDGameRekey { static var carried: [(String, String)] = []; static func carry(from old: String, to new: String) { carried.append((old, new)) } }\n"
    + "final class LibraryFixture {\n    var entries: [LibraryEntry] = []\n    var readOnly = false\n"
    + "    @discardableResult func persist(_ next: [LibraryEntry]) -> Bool { guard !readOnly else { return false }; entries = next; return true }\n"
    + rebase + "\n}\n"
)

swiftc = os.environ.get("SWIFTC") or shutil.which("swiftc")
if sys.platform != "darwin" or not swiftc:
    check("macOS with swift is here for the native part", not args.require_swift)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-external-") as tmp:
        d = Path(tmp)
        (d / "main.swift").write_text(fixtures + native_main)
        compiled = subprocess.run([swiftc, "-swift-version", "5", "-sanitize=address", str(d / "main.swift"),
                                   *[str(app / n) for n in ["ExternalStorage.swift", "SteamInstall.swift", "SteamKeyValues.swift"]],
                                   "-o", str(d / "check")], capture_output=True, text=True)
        check("the production pieces compile on the host", compiled.returncode == 0)
        if compiled.returncode != 0:
            print(compiled.stderr[-4000:])
        else:
            ran = subprocess.run([str(d / "check")], capture_output=True, text=True,
                                 env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"), timeout=300)
            print(ran.stdout, end="")
            check("every native case passes", ran.returncode == 0)
            if ran.returncode != 0:
                print(ran.stderr[-4000:])

if failed:
    print(f"\n{len(failed)} check(s) failed")
    sys.exit(1)
print("\ncheck-external-storage: all checks passed")
