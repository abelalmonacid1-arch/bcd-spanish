#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Documents/bcd.cfg is the one configuration file.

build/madeira_cfg.h and app/Madeira/MadeiraConfig.swift are compiled and run on real files:
madeira.cfg and the one-value madeira-<key>.txt files are never read or changed, the game's own
file wins over bcd.cfg, and set(), applyGame() and resetOverrides() write what they should.

Run with python3; --require-swift fails when swiftc is missing (the macOS build runner).
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CC = os.environ.get("CC") or shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
SWIFTC = os.environ.get("SWIFTC") or shutil.which("swiftc")
failures = []


def check(ok, what, detail=None):
    print(("ok:   " if ok else "FAIL: ") + what + ("" if ok or detail is None else "\n      " + str(detail)))
    if not ok:
        failures.append(what)


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8", errors="replace")


# ---- 1. the native reader -------------------------------------------------------------------
HARNESS_C = r'''
#include <stdio.h>
#include "madeira_cfg.h"
int main(int argc, char **argv)
{
    int i;
    printf("present=%d\n", madeira_cfg_present());
    for (i = 1; i < argc; i++) {
        char v[256];
        int found = madeira_cfg_get(argv[i], v, sizeof v);
        printf("%s=%s\n", argv[i], found ? v : "<unset>");
    }
    return 0;
}
'''

with tempfile.TemporaryDirectory(prefix="bcd-file-names-") as tmp:
    tmp = Path(tmp)
    (tmp / "c.c").write_text(HARNESS_C)
    cc = subprocess.run([CC, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                         "-I", str(ROOT / "build"), str(tmp / "c.c"), "-o", str(tmp / "c")],
                        capture_output=True, text=True) if CC else None
    check(cc is not None and cc.returncode == 0, "build/madeira_cfg.h compiles into a reader on the host",
          cc.stderr[-2000:] if cc else "no C compiler")

    if cc is not None and cc.returncode == 0:
        def native(docs, game=None, keys=("pool", "wx", "vram-mb")):
            env = {k: v for k, v in os.environ.items() if not k.startswith("MADEIRA_") and k != "CFFIXED_USER_HOME"}
            env.update(MADEIRA_DOCS_DIR=str(docs), HOME=str(tmp))
            if game is not None:
                env["MADEIRA_CFG_GAME"] = str(game)
            out = subprocess.run([str(tmp / "c")] + list(keys), capture_output=True, text=True, env=env, check=True).stdout
            return dict(line.split("=", 1) for line in out.split())

        def documents(name, files):
            d = tmp / name
            d.mkdir()
            for file, text in files.items():
                (d / file).write_text(text)
            return d

        old_files = {"madeira.cfg": "pool = 512\nwx = 0\n", "madeira-vram-mb.txt": "3072\n", "madeira-pool.txt": "640\n"}
        r = native(documents("new-only", {"bcd.cfg": "pool = 896\nwx = 1\n"}))
        check(r == {"present": "1", "pool": "896", "wx": "1", "vram-mb": "<unset>"}, "bcd.cfg alone: read", r)
        r = native(documents("old-only", old_files))
        check(r == {"present": "0", "pool": "<unset>", "wx": "<unset>", "vram-mb": "<unset>"},
              "only madeira.cfg and madeira-<key>.txt: not read, every key unset", r)
        both = documents("both", dict(old_files, **{"bcd.cfg": "wx = 1\n"}))
        r = native(both)
        check(r == {"present": "1", "pool": "<unset>", "wx": "1", "vram-mb": "<unset>"},
              "bcd.cfg beside the old files: bcd.cfg only, nothing merged from them", r)
        check((both / "madeira.cfg").read_text() == old_files["madeira.cfg"] and (both / "madeira-pool.txt").exists(),
              "the native reader leaves the old files as they were")
        (tmp / "game.cfg").write_text("pool = 384\n")
        r = native(both, game=tmp / "game.cfg")
        check(r["pool"] == "384" and r["wx"] == "1", "the game's own file still wins over bcd.cfg", r)
        r = native(documents("none", {}))
        check(r == {"present": "0", "pool": "<unset>", "wx": "<unset>", "vram-mb": "<unset>"}, "no file: every key unset", r)

    # ---- 2. the Swift reader and writer ---------------------------------------------------------
    config_swift = read("app/Madeira/MadeiraConfig.swift")
    harness_swift = r'''
import Foundation
var failed = 0
func expect(_ cond: Bool, _ what: String) { print((cond ? "ok:   " : "FAIL: ") + "Swift: " + what); if !cond { failed += 1 } }
let docs = MadeiraConfig.documents!
try? FileManager.default.createDirectory(at: docs, withIntermediateDirectories: true)
let old = docs.appendingPathComponent("madeira.cfg"), oldOne = docs.appendingPathComponent("madeira-pool.txt")
try! "pool = 512\nwx = 0\n".write(to: old, atomically: true, encoding: .utf8)
try! "640\n".write(to: oldOne, atomically: true, encoding: .utf8)
expect(MadeiraConfig.url?.lastPathComponent == "bcd.cfg", "the file is Documents/bcd.cfg")
expect(!MadeiraConfig.present && MadeiraConfig.get("pool") == nil && MadeiraConfig.get("wx") == nil,
       "only the old files: nothing is read")
expect((try? MadeiraConfig.resetOverrides(keeping: ["pool"])) == 0 && !MadeiraConfig.present,
       "reset of a fresh install creates no file")
expect(MadeiraConfig.set("swap-mb", "2048"), "set() writes")
let new = docs.appendingPathComponent("bcd.cfg")
expect((try? String(contentsOf: new, encoding: .utf8)) == "swap-mb = 2048\n", "set() creates bcd.cfg with that one line")
expect((try? String(contentsOf: old, encoding: .utf8)) == "pool = 512\nwx = 0\n" && FileManager.default.fileExists(atPath: oldOne.path),
       "set() leaves madeira.cfg and madeira-pool.txt as they were")
expect(MadeiraConfig.present && MadeiraConfig.get("swap-mb") == "2048" && MadeiraConfig.get("pool") == nil,
       "bcd.cfg is read; the old files still are not")
expect(MadeiraConfig.gameURL?.lastPathComponent == "bcd-game.cfg", "a library game's merged lines go to bcd-game.cfg")
// The merged game config (the entry's lines, then the game's own GameConfigs file): its own
// comment line says BCD. Only inside the scratch home (CFFIXED_USER_HOME), never the real one.
let home = ProcessInfo.processInfo.environment["HOME"]!
if let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first,
   support.standardizedFileURL.path.hasPrefix(URL(fileURLWithPath: home).standardizedFileURL.path) {
    let configs = support.appendingPathComponent("GameConfigs", isDirectory: true)
    try! FileManager.default.createDirectory(at: configs, withIntermediateDirectories: true)
    let own = configs.appendingPathComponent("0123456789abcdef.cfg")
    try! "pool = 384\n".write(to: own, atomically: true, encoding: .utf8)
    setenv("MADEIRA_CFG_GAME", own.path, 1)
    let pairs = (try? MadeiraConfig.applyGame("fence-chain = 6\n")) ?? [:]
    let merged = (try? String(contentsOf: MadeiraConfig.gameURL!, encoding: .utf8)) ?? ""
    expect(pairs["pool"] == "384" && pairs["fence-chain"] == "6"
           && getenv("MADEIRA_CFG_GAME").map { String(cString: $0) } == MadeiraConfig.gameURL!.path,
           "applyGame merges the entry's lines and the game's file into bcd-game.cfg")
    expect(merged.contains("# BCD: the game's own file (0123456789abcdef.cfg)")
           && merged.range(of: "madeira", options: .caseInsensitive) == nil,
           "the merged game config says nothing of Madeira")
} else {
    print("skip: Application Support is outside the scratch home here; the merged game config is not checked")
}
let bom = Data([0xef, 0xbb, 0xbf])
let retained = Data("# caf".utf8) + Data([0xe9]) + Data(" = comment\r\n\r\nnot an assignment\n = invalid\n".utf8)
let memory = Data("  pool  =  640".utf8)
let custom = Data("user.opt = first\r\nuser.opt=last=part\nfence-chain = 6\r\n".utf8)
let fixture = bom + custom + retained + memory
let gameBefore = MadeiraConfig.gameURL.flatMap { try? Data(contentsOf: $0) }
let gameEnv = getenv("MADEIRA_CFG_GAME").map { String(cString: $0) }
try! fixture.write(to: new)
expect((try? MadeiraConfig.resetOverrides(keeping: ["pool"])) == 2, "all copies of each override removed together")
expect((try? Data(contentsOf: new)) == bom + retained + memory, "BOM, non-UTF8 comments, CRLF, malformed lines and dedicated memory are byte-exact")
expect((try? MadeiraConfig.resetOverrides(keeping: ["pool"])) == 0 && MadeiraConfig.all() == ["pool": "640"], "repeat reset is a no-op")
expect(gameEnv == getenv("MADEIRA_CFG_GAME").map { String(cString: $0) } &&
       gameBefore == MadeiraConfig.gameURL.flatMap { try? Data(contentsOf: $0) }, "reset leaves the active per-game config and launch environment intact")
try! FileManager.default.removeItem(at: new)
try! FileManager.default.createDirectory(at: new, withIntermediateDirectories: false)
let sentinel = new.appendingPathComponent("must-survive")
try! memory.write(to: sentinel)
do { _ = try MadeiraConfig.resetOverrides(keeping: []); expect(false, "unreadable config must report an error") }
catch { expect((try? Data(contentsOf: sentinel)) == memory, "read failure leaves the original intact") }
exit(failed == 0 ? 0 : 1)
'''
    if SWIFTC:
        swift_copy = config_swift
        docs_expr = "FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first"
        check(docs_expr in swift_copy, "MadeiraConfig.documents is the app's Documents folder")
        # As check-cfg-early-docs.py: Linux Foundation takes .documentDirectory from the passwd home.
        swift_copy = swift_copy.replace(docs_expr, 'URL(fileURLWithPath: ProcessInfo.processInfo.environment["HOME"]! + "/Documents")')
        (tmp / "MadeiraConfig.swift").write_text(swift_copy)
        (tmp / "main.swift").write_text(harness_swift)
        build = subprocess.run([SWIFTC, str(tmp / "MadeiraConfig.swift"), str(tmp / "main.swift"), "-o", str(tmp / "s")],
                               capture_output=True, text=True)
        check(build.returncode == 0, "MadeiraConfig.swift compiles on its own", build.stderr[-2000:])
        if build.returncode == 0:
            home = tmp / "swift-home"
            home.mkdir()
            env = dict(os.environ, HOME=str(home), CFFIXED_USER_HOME=str(home))
            r = subprocess.run([str(tmp / "s")], capture_output=True, text=True, env=env)
            sys.stdout.write(r.stdout)
            check(r.returncode == 0, "the Swift reader and writer use bcd.cfg only", r.stderr[-1000:])
    elif "--require-swift" in sys.argv:
        check(False, "swiftc is required (--require-swift)")
    else:
        print("skip: swiftc not found, the Swift reader and writer are not checked")

print("PASS: BCD's file names" if not failures else f"FAILED: {len(failures)} check(s)")
sys.exit(1 if failures else 0)
