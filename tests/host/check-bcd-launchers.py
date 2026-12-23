#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""PC launchers in BCD's Library (Battle.net, EA app) and Wine Gecko for their installers
(app/Madeira/BCDLaunchers.swift, BCDLauncherDownload.swift, BCDGecko.swift; docs/BCD-UI-ARCHITECTURE.md).

  check-bcd-launchers.py [--require-swift]
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"

ap = argparse.ArgumentParser()
ap.add_argument("--require-swift", action="store_true")
args = ap.parse_args()
failures = 0


def check(cond, what, detail=""):
    global failures
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)) if detail and not cond else ""))
    if not cond:
        failures += 1


# ---- the compiled checks ------------------------------------------------------------------------
SWIFTC = os.environ.get("SWIFTC") or shutil.which("swiftc")
if not SWIFTC:
    print("SKIP: no swiftc for the compiled checks")
    if args.require_swift:
        check(False, "swiftc is required (--require-swift)")
    sys.exit(1 if failures else 0)


def wine_source():
    for base in [os.environ.get("BCD_WINE_SRC"), str(R / "wine"), str(Path.home() / "madeira-bcd/wine")]:
        if base and (Path(base) / "dlls/appwiz.cpl/addons.c").exists():
            return Path(base) / "dlls/appwiz.cpl/addons.c"
    return None


addons = wine_source()
pins = {}
if addons:
    text = addons.read_text()
    version = re.search(r'#define GECKO_VERSION "([^"]+)"', text)
    x86 = re.search(r'#ifdef __i386__\s*#define GECKO_ARCH "x86"\s*#define GECKO_SHA "([0-9a-f]{64})"', text)
    x64 = re.search(r'#elif defined\(__x86_64__\)\s*#define GECKO_ARCH "x86_64"\s*#define GECKO_SHA "([0-9a-f]{64})"', text)
    pins = {"version": version and version.group(1), "x86": x86 and x86.group(1), "x86_64": x64 and x64.group(1)}
    check(all(pins.values()), "addons.c's Gecko constants were read", pins)
else:
    print("SKIP: dlls/appwiz.cpl/addons.c is not in this checkout (wine/ not checked out; BCD_WINE_SRC names another copy): Gecko's pins are compared when it is")

DRIVER = r'''
import CryptoKit
import Foundation

final class Mock: URLProtocol {
    nonisolated(unsafe) static var seen: [String] = []
    nonisolated(unsafe) static var routes: [String: (Int, Data, [String: String])] = [:]   // "host/path" -> status, body, headers
    nonisolated(unsafe) static var redirects: [String: String] = [:]                        // "host/path" -> target
    static let lock = NSLock()
    static func configuration() -> URLSessionConfiguration {
        let c = BCDLauncherDownloader.configuration()
        c.protocolClasses = [Mock.self]
        return c
    }
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}
    override func startLoading() {
        let url = request.url!
        let key = (url.host ?? "") + url.path
        Mock.lock.lock(); Mock.seen.append(BCDLauncherNet.origin(url)); Mock.lock.unlock()
        if let target = Mock.redirects[key] {
            let response = HTTPURLResponse(url: url, statusCode: 302, httpVersion: "HTTP/1.1", headerFields: ["Location": target])!
            client?.urlProtocol(self, wasRedirectedTo: URLRequest(url: URL(string: target)!), redirectResponse: response)
            client?.urlProtocolDidFinishLoading(self)
            return
        }
        let (status, body, headers) = Mock.routes[key] ?? (404, Data("not here".utf8), [:])
        var fields = headers
        if fields["Content-Length"] == nil { fields["Content-Length"] = String(body.count) }
        let response = HTTPURLResponse(url: url, statusCode: status, httpVersion: "HTTP/1.1", headerFields: fields)!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: body)
        client?.urlProtocolDidFinishLoading(self)
    }
}

var failed = false
func check(_ cond: Bool, _ what: String, _ detail: String = "") {
    print((cond ? "ok   " : "FAIL ") + what + (cond || detail.isEmpty ? "" : "  [" + detail + "]"))
    if !cond { failed = true }
}

func fakePE(size: Int, machine: Int = 0x14C, signed: Bool = true, pe32plus: Bool = false) -> Data {
    var d = Data(count: size)
    d[0] = 0x4D; d[1] = 0x5A
    let pe = 0x80
    d[0x3C] = UInt8(pe)
    d.replaceSubrange(pe..<pe + 4, with: [0x50, 0x45, 0, 0])
    d[pe + 4] = UInt8(machine & 0xFF); d[pe + 5] = UInt8(machine >> 8)
    let optional = pe32plus ? 240 : 224
    d[pe + 20] = UInt8(optional & 0xFF); d[pe + 21] = UInt8(optional >> 8)
    d[pe + 24] = pe32plus ? 0x0B : 0x0B; d[pe + 25] = pe32plus ? 0x02 : 0x01
    let directories = pe + 24 + (pe32plus ? 112 : 96)
    d[directories - 4] = 16
    if signed {
        func put(_ at: Int, _ v: Int) { for i in 0..<4 { d[at + i] = UInt8((v >> (8 * i)) & 0xFF) } }
        put(directories + 32, size - 1000)
        put(directories + 36, 600)
    }
    return d
}

func sha(_ d: Data) -> String { SHA256.hash(data: d).map { String(format: "%02x", $0) }.joined() }

func tempFolder(_ name: String) -> URL {
    let url = FileManager.default.temporaryDirectory.appendingPathComponent("bcd-launchers-\(name)-\(UUID().uuidString)")
    try! FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
    return url
}

func touch(_ url: URL, _ data: Data = Data("x".utf8)) {
    try! FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    try! data.write(to: url)
}

@MainActor final class FakeEngine: BCDLauncherEngine {
    var calls: [String] = []
    var installed: [String: String] = [:]
    var blocker: String?
    var componentNeeded = false
    var installerError: Error?
    var componentError: Error?
    var hold = false
    func installedProgram(_ spec: BCDLauncherSpec) -> String? { installed[spec.id] }
    func sessionBlocker() -> String? { calls.append("blocker"); return blocker }
    func downloadInstaller(_ spec: BCDLauncherSpec, progress: @escaping @Sendable (Int64, Int64) -> Void) async throws {
        calls.append("installer-download")
        progress(1_000, 4_000)
        if hold { try await Task.sleep(nanoseconds: 5_000_000_000) }
        if let installerError { throw installerError }
    }
    func cancelDownload() { calls.append("cancel") }
    func missingComponent(_ spec: BCDLauncherSpec) -> String? { spec.needsGecko && componentNeeded ? "the HTML engine" : nil }
    func downloadComponent(_ spec: BCDLauncherSpec, progress: @escaping @Sendable (Int64, Int64) -> Void) async throws {
        calls.append("component-download")
        progress(5, 10)
        if let componentError { throw componentError }
    }
    func startInstaller(_ spec: BCDLauncherSpec) { calls.append("start-installer:" + spec.id) }
    func startLauncher(_ spec: BCDLauncherSpec, program: String) { calls.append("start-launcher:" + spec.id + ":" + program) }
}

@MainActor func waitIdle(_ model: BCDLauncherModel) async {
    for _ in 0..<400 { if !model.busy { return }; try? await Task.sleep(nanoseconds: 10_000_000) }
}

@main struct Driver {
    @MainActor static func main() async {
        let specs = BCDLauncherSpec.all
        // ---- the table
        check(Set(specs.map(\.id)).count == specs.count && Set(specs.map(\.entryID) + specs.map(\.setupEntryID)).count == specs.count * 2
              && (specs.map(\.entryID) + specs.map(\.setupEntryID)).allSatisfy { UUID(uuidString: $0) != nil }
              && !(specs.map(\.entryID) + specs.map(\.setupEntryID)).contains("AF046C35-C32A-497B-92BC-0BBD14F8CB61"),
              "ids and entry ids are unique UUIDs, none the Windows desktop's")
        let bn = BCDLauncherSpec.battlenet, ea = BCDLauncherSpec.eaApp
        for s in specs {
            check(BCDLauncherNet.isAllowed(s.installerURL, hosts: s.hosts) && s.installerURL.scheme == "https" && s.hosts.contains(s.installerURL.host!),
                  "\(s.title): the installer address is https on its download host")
            check(s.programs.allSatisfy { !$0.hasPrefix("/") && !$0.contains("..") && !$0.contains("\\") && $0.hasSuffix(".exe") },
                  "\(s.title): programs are drive_c-relative .exe paths with /")
            check(s.installerWindowsPath == "C:\\bcd-launchers\\" + s.installerFile && s.installerRelativePath == "bcd-launchers/" + s.installerFile,
                  "\(s.title): the installer is saved in C:\\bcd-launchers")
        }
        let ok = URL(string: "https://downloader.battle.net/x")!
        check(BCDLauncherNet.isAllowed(ok, hosts: bn.hosts), "the address check takes https on the host")
        for (what, text) in [("http", "http://downloader.battle.net/x"), ("another host", "https://example.com/x"),
                             ("a look-alike", "https://downloader.battle.net.evil.example/x"), ("a port", "https://downloader.battle.net:8443/x"),
                             ("a user name", "https://user@downloader.battle.net/x"), ("a parent host", "https://battle.net/x")] {
            check(!BCDLauncherNet.isAllowed(URL(string: text)!, hosts: bn.hosts), "the address check refuses \(what)")
        }
        check(BCDLauncherNet.origin(URL(string: "https://downloader.battle.net/download/x?token=1")!) == "https://downloader.battle.net", "an origin has no path or query")
        check(bn.companyPossessive == "Blizzard's" && ea.companyPossessive == "Electronic Arts'" && ea.namedFirst == "The EA app" && bn.named == "Battle.net",
              "sentences name each launcher properly")

        // ---- installed detection
        let drive = tempFolder("drive")
        check(BCDLauncherFiles.installedProgram(bn, in: drive) == nil, "nothing in drive_c: not installed")
        touch(drive.appendingPathComponent("Program Files (x86)/Battle.net/Battle Net Notes.txt"))
        check(BCDLauncherFiles.installedProgram(bn, in: drive) == nil, "another file in the folder is no program")
        try! FileManager.default.createDirectory(at: drive.appendingPathComponent("Program Files (x86)/Battle.net/Battle.net.exe"), withIntermediateDirectories: true)
        check(BCDLauncherFiles.installedProgram(bn, in: drive) == nil, "a folder named like the program is no program")
        try! FileManager.default.removeItem(at: drive.appendingPathComponent("Program Files (x86)/Battle.net/Battle.net.exe"))
        touch(drive.appendingPathComponent("Program Files (x86)/Battle.net/Battle.net Launcher.exe"))
        check(BCDLauncherFiles.installedProgram(bn, in: drive) == "Program Files (x86)/Battle.net/Battle.net Launcher.exe", "only the second choice there: it is the program")
        touch(drive.appendingPathComponent("Program Files (x86)/Battle.net/Battle.net.exe"))
        check(BCDLauncherFiles.installedProgram(bn, in: drive) == "Program Files (x86)/Battle.net/Battle.net.exe", "both there: the first choice wins")
        let other = tempFolder("drive2")
        touch(other.appendingPathComponent("program files (x86)/BATTLE.NET/battle.net.EXE"))
        check(BCDLauncherFiles.installedProgram(bn, in: other) == "program files (x86)/BATTLE.NET/battle.net.EXE", "another spelling of the folders is found, as spelled on disk")
        let linked = tempFolder("drive3"), outside = tempFolder("outside")
        touch(outside.appendingPathComponent("Battle.net.exe"))
        try! FileManager.default.createDirectory(at: linked.appendingPathComponent("Program Files (x86)"), withIntermediateDirectories: true)
        try! FileManager.default.createSymbolicLink(at: linked.appendingPathComponent("Program Files (x86)/Battle.net"), withDestinationURL: outside)
        check(BCDLauncherFiles.installedProgram(bn, in: linked) == nil, "a link out of drive_c is not the launcher")
        touch(drive.appendingPathComponent("Program Files/Electronic Arts/EA Desktop/EA Desktop/EALauncher.exe"))
        check(BCDLauncherFiles.installedProgram(ea, in: drive) == "Program Files/Electronic Arts/EA Desktop/EA Desktop/EALauncher.exe", "the EA app's second choice is found")
        check(BCDLauncherFiles.resolve("../x.exe", in: drive) == nil && BCDLauncherFiles.resolve("", in: drive) == nil, "paths that leave drive_c or are empty are none")
        // 2026-10-24: the EA app's junction "EA Desktop\EA Desktop" is Wine's own reparse data, no folder here; the versioned folder is found
        let junction = tempFolder("drive-ea")
        touch(junction.appendingPathComponent("Program Files/Electronic Arts/EA Desktop/EA Desktop"))   // a plain file, as the reparse point looks
        touch(junction.appendingPathComponent("Program Files/Electronic Arts/EA Desktop/13.9.0.1/EA Desktop/EALauncher.exe"))
        touch(junction.appendingPathComponent("Program Files/Electronic Arts/EA Desktop/13.813.1.6327/EA Desktop/EADesktop.exe"))
        touch(junction.appendingPathComponent("Program Files/Electronic Arts/EA Desktop/13.813.1.6327/EA Desktop/EALauncher.exe"))
        check(BCDLauncherFiles.installedProgram(ea, in: junction) == "Program Files/Electronic Arts/EA Desktop/13.813.1.6327/EA Desktop/EADesktop.exe",
              "the EA app behind its junction: the highest version folder's program is found")
        check(BCDLauncherFiles.resolve("Program Files/*/x.exe", in: junction) == nil && BCDLauncherFiles.resolve("*/a/*/b.exe", in: junction) == nil,
              "a wildcard finds nothing that is not there, and only one inner wildcard counts")

        // ---- the session start
        let installerStart = BCDLauncherStart.installer(bn)
        let programStart = BCDLauncherStart.program(bn, relative: "Program Files (x86)/Battle.net/Battle.net.exe")
        check(installerStart.windowsPath == "C:\\bcd-launchers\\Battle.net-Setup.exe" && installerStart.arguments == "" && installerStart.inWineDesktop && installerStart.startServices,
              "the installer starts in a Wine desktop with services: its C:\\ path, no arguments")
        check(programStart.windowsPath == "C:\\Program Files (x86)\\Battle.net\\Battle.net.exe" && programStart.inWineDesktop && programStart.startServices
              && programStart.arguments == "--in-process-gpu --disable-gpu-process-for-dx12-info-collection --disable-site-isolation-trials --renderer-process-limit=2",
              "the launcher starts in a Wine desktop with services: its C:\\ path and Battle.net's Chromium switches (build 599)")
        let table = programStart.arguments
        check(BCDLauncherArguments.merged("", table: table) == table && BCDLauncherArguments.merged("--old-switch", table: table) == table,
              "an entry without the table's switches first gets them (build 599)")
        check(BCDLauncherArguments.merged(table + " --renderer-process-limit=1", table: table) == table + " --renderer-process-limit=1"
              && BCDLauncherArguments.merged("  " + table + " --x  ", table: table) == table + " --x",
              "what the player typed after the table's switches is kept (a trial added at the end)")
        check(BCDLauncherArguments.merged("-windowed", table: "") == "-windowed", "a launcher with no switches leaves the player's arguments alone")
        check(programStart.sessionConfig == bn.sessionConfig && installerStart.sessionConfig == bn.sessionConfig + bn.installerOnlyConfig,
              "both starts carry the table's session lines, the installer's also its own (round 625)")
        let eaInstaller = BCDLauncherStart.installer(ea)
        let eaProgram = BCDLauncherStart.program(ea, relative: "Program Files/Electronic Arts/EA Desktop/EA Desktop/EADesktop.exe")
        check(eaProgram.sessionConfig == ea.sessionConfig + ["env.MADEIRA_SC_PA_POOLS = 2", "env.MADEIRA_EA_CEF = 1", "env.MADEIRA_ALIAS_RELEASE = 1"]
              && eaInstaller.sessionConfig == ea.sessionConfig && !eaInstaller.sessionConfig.contains("env.MADEIRA_EA_CEF = 1"),
              "the EA app's program starts with them, its installer without")
        let lines = ["env.MADEIRA_GDI_SHARED_SECTION = 1", "env.MADEIRA_MSIEXEC_SYSTEM32 = 1"]
        let first = BCDLauncherConfig.merged(nil, lines: lines, id: "battlenet")
        check(first == [BCDLauncherConfig.opening("battlenet")] .joined() + "\n" + lines.joined(separator: "\n") + "\n" + BCDLauncherConfig.closing, "an entry with no config gets the block", first ?? "nil")
        check(BCDLauncherConfig.merged(first, lines: lines, id: "battlenet") == first, "merging again changes nothing")
        let own = "env.MADEIRA_GDI_SHARED_SECTION = 0\nenv.OTHER = 5"
        let mixed = BCDLauncherConfig.merged(own, lines: lines, id: "battlenet")!
        check(mixed.hasPrefix(own) && mixed.contains("env.MADEIRA_MSIEXEC_SYSTEM32 = 1") && mixed.components(separatedBy: "env.MADEIRA_GDI_SHARED_SECTION").count == 2,
              "a key the player wrote is kept and the table's line for it is dropped", mixed)
        let changed = BCDLauncherConfig.merged(mixed, lines: ["env.MADEIRA_MSIEXEC_SYSTEM32 = 0"], id: "battlenet")!
        check(changed.contains("MSIEXEC_SYSTEM32 = 0") && !changed.contains("MSIEXEC_SYSTEM32 = 1") && changed.hasPrefix(own), "a changed table rewrites the block and leaves the player's lines")
        check(BCDLauncherConfig.merged(first, lines: [], id: "battlenet") == nil, "no lines left: no config")
        check(BCDLauncherConfig.merged("a = 1", lines: lines, id: "eaapp")!.hasPrefix("a = 1\n# BCD launcher settings (eaapp)"), "another launcher's block is its own")

        // ---- the header of an installer
        check(BCDLauncherPE.inspect(fakePE(size: 4096)) == .init(machine: 0x14C, signed: true), "a signed x86 program is read")
        check(BCDLauncherPE.inspect(fakePE(size: 4096, machine: 0x8664, signed: false, pe32plus: true)) == .init(machine: 0x8664, signed: false), "an unsigned x64 program is read")
        check(BCDLauncherPE.inspect(Data("<html>Not found</html>".utf8)) == nil && BCDLauncherPE.inspect(Data()) == nil && BCDLauncherPE.inspect(fakePE(size: 4096, machine: 0xAA64)) == nil
              && BCDLauncherPE.inspect(fakePE(size: 4096).prefix(0x90)) == nil, "an error page, nothing, an ARM64 image and a truncated file are not programs")

        // ---- the download
        let installer = fakePE(size: 400_000)
        let folder = tempFolder("download")
        var log: [String] = []
        func fetch(_ spec: BCDLauncherSpec, url: URL? = nil) async -> Result<URL, Error> {
            do {
                let result = try await BCDLauncherInstaller.fetch(spec, into: folder, url: url, configuration: Mock.configuration(), log: { log.append($0) }, progress: { _, _ in })
                return .success(result)
            } catch { return .failure(error) }
        }
        func reason(_ r: Result<URL, Error>) -> String { if case .failure(let e) = r { return (e as? BCDLauncherError)?.logReason ?? "other" }; return "ok" }
        let dl = "downloader.battle.net/download/getInstallerForGame"
        Mock.redirects[dl] = "https://downloader.battle.net/download/installer/win/1.0.68/Battle.net-Setup.exe"
        Mock.routes["downloader.battle.net/download/installer/win/1.0.68/Battle.net-Setup.exe"] = (200, installer, [:])
        let good = await fetch(bn)
        let kept = folder.appendingPathComponent("Battle.net-Setup.exe")
        check({ if case .success(let u) = good { return u == kept && (try? Data(contentsOf: kept)) == installer }; return false }(), "the answer is followed to the same host and kept as Battle.net-Setup.exe")
        check(!FileManager.default.fileExists(atPath: folder.appendingPathComponent("Battle.net-Setup.exe.part").path), "no partial file is left")
        check(log.contains { $0.hasPrefix("[launcher] battlenet installer kept bytes=400000 bits=32 signed=1") }, "the log says what was kept", log.joined(separator: " | "))
        check(log.allSatisfy { !$0.contains("?") && !$0.contains("getInstallerForGame") && !$0.contains("/download/") }, "the log names hosts, never an address with a path or query", log.joined(separator: " | "))
        for (what, target, expected) in [("another host", "https://evil.example.net/Battle.net-Setup.exe", "redirected"),
                                         ("a look-alike host", "https://downloader.battle.net.evil.example.net/x.exe", "redirected"),
                                         ("http", "http://downloader.battle.net/download/installer/x.exe", "redirected"),
                                         ("a port", "https://downloader.battle.net:8443/download/installer/x.exe", "redirected")] {
            Mock.redirects[dl] = target
            let r = await fetch(bn)
            check(reason(r) == expected, "a redirect to \(what) is refused", reason(r))
            check(!FileManager.default.fileExists(atPath: folder.appendingPathComponent("Battle.net-Setup.exe.part").path), "…and leaves no partial file")
        }
        Mock.redirects[dl] = "https://downloader.battle.net/gone"
        check(reason(await fetch(bn)) == "http-404", "a 404 is said")
        Mock.redirects[dl] = nil
        Mock.routes[dl] = (503, Data("busy".utf8), [:])
        check(reason(await fetch(bn)) == "http-503", "a 503 is said")
        Mock.routes[dl] = (200, Data(repeating: 0x20, count: 400_000), [:])
        check(reason(await fetch(bn)) == "not-an-installer", "a page that is no program is not kept")
        Mock.routes[dl] = (200, Data("short".utf8), [:])
        check(reason(await fetch(bn)) == "not-an-installer", "a tiny answer is not kept")
        Mock.routes[dl] = (200, Data(count: 1 << 20), ["Content-Length": String(300 << 20)])
        check(reason(await fetch(bn)) == "too-large", "an oversized answer is stopped")
        check(reason(await fetch(bn, url: URL(string: "https://example.com/x")!)) == "redirected", "a first address off the host is refused before any request")
        check((try? Data(contentsOf: kept)) == installer, "a refused download leaves the earlier copy alone")
        check(BCDLauncherError.http(404, company: "Blizzard").errorDescription!.contains("Blizzard's download server answered 404"), "the words name the company and the status")
        check(Mock.seen.allSatisfy { !$0.contains("?") }, "the requests the mock saw are origins")

        // ---- the model
        let engine = FakeEngine()
        let model = BCDLauncherModel(engine: engine)
        model.settleSeconds = 0.05
        check(!model.status(bn).installed && model.available, "the model starts with nothing installed")
        model.install(bn)
        check(model.status(bn).download != nil && model.busy, "Install shows the download at once")
        model.install(ea)
        await waitIdle(model)
        check(engine.calls == ["blocker", "installer-download", "start-installer:battlenet"], "Install: blocker, download, then the installer starts", engine.calls.joined(separator: ","))
        engine.calls = []
        engine.componentNeeded = true
        model.install(ea)
        await waitIdle(model)
        check(engine.calls == ["blocker", "installer-download", "component-download", "start-installer:eaapp"], "the EA app: the HTML engine is downloaded between the installer and its start", engine.calls.joined(separator: ","))
        engine.calls = []
        model.install(bn)
        await waitIdle(model)
        check(engine.calls == ["blocker", "installer-download", "start-installer:battlenet"], "Battle.net never downloads the HTML engine", engine.calls.joined(separator: ","))
        engine.calls = []
        engine.blocker = "Restart BCD."
        model.install(bn)
        check(model.status(bn).message == "Restart BCD." && !model.busy && engine.calls == ["blocker"], "a blocked session says why and downloads nothing")
        engine.blocker = nil
        engine.installerError = BCDLauncherError.http(503, company: "Blizzard")
        engine.calls = []
        model.install(bn)
        await waitIdle(model)
        check(model.status(bn).message?.contains("503") == true && engine.calls.last == "installer-download", "a failed download is said in the card and nothing starts")
        engine.installerError = nil
        engine.componentError = BCDLauncherError.checksum(what: "HTML engine")
        engine.calls = []
        model.install(ea)
        await waitIdle(model)
        check(model.status(ea).message?.contains("checksum") == true && !engine.calls.contains("start-installer:eaapp"), "a failed HTML engine stops the install and says why")
        engine.componentError = nil; engine.componentNeeded = false
        engine.hold = true
        engine.calls = []
        model.install(bn)
        try? await Task.sleep(nanoseconds: 50_000_000)
        model.cancel(bn)
        await waitIdle(model)
        check(engine.calls.contains("cancel") && model.status(bn).message == nil && !engine.calls.contains("start-installer:battlenet"), "Cancel stops the download without a message and starts nothing")
        engine.hold = false
        engine.calls = []
        model.open(bn)
        check(model.status(bn).message?.contains("isn't installed") == true && engine.calls.isEmpty, "Open with nothing installed says so")
        engine.installed["battlenet"] = "Program Files (x86)/Battle.net/Battle.net.exe"
        model.refresh()
        check(model.status(bn).installed, "refresh finds the launcher")
        model.open(bn)
        model.open(bn)
        check(engine.calls == ["blocker", "start-launcher:battlenet:Program Files (x86)/Battle.net/Battle.net.exe"], "Open starts the installed program once; a second tap while it starts does nothing", engine.calls.joined(separator: ","))
        await waitIdle(model)

        // ---- Wine Gecko
        let packages = BCDGeckoPin.packages
        check(packages.map(\.arch) == ["x86", "x86_64"] && packages.allSatisfy { $0.sha256.count == 64 && $0.sha256.allSatisfy(\.isHexDigit) },
              "Gecko: two packages with 64-digit SHA-256 values")
        check(packages.map(\.file) == ["wine-gecko-\(BCDGeckoPin.version)-x86.msi", "wine-gecko-\(BCDGeckoPin.version)-x86_64.msi"]
              && packages.allSatisfy { $0.url.absoluteString == "https://dl.winehq.org/wine/wine-gecko/\(BCDGeckoPin.version)/" + $0.file && BCDLauncherNet.isAllowed($0.url, hosts: BCDGeckoPin.hosts) },
              "Gecko: file names follow addons.c's pattern and every address is https on dl.winehq.org")
        print("GECKO-PINS \(BCDGeckoPin.version) \(packages[0].sha256) \(packages[1].sha256)")
        let root = tempFolder("gecko")
        let pathOK = packages.allSatisfy { BCDGeckoFiles.file(root, $0).path == BCDGeckoFiles.cacheFolder(root).path + "/wine/" + $0.file }
        check(pathOK, "Gecko: the files sit at <cache>/wine/<file>, where addons.c looks under WINE_HOST_XDG_CACHE_HOME")
        var exported: [String: String] = [:]
        check(BCDGeckoFiles.exportEnvironment(root: root, set: { exported[$0] = $1 }) == nil && exported.isEmpty, "Gecko: not downloaded, nothing is exported")
        for p in packages {
            let file = BCDGeckoFiles.file(root, p)
            try! FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
            FileManager.default.createFile(atPath: file.path, contents: nil)
            let h = try! FileHandle(forWritingTo: file); try! h.truncate(atOffset: UInt64(p.bytes - 1)); try! h.close()   // a file of the pinned size (a hole)
        }
        check(BCDGeckoFiles.ready(root) == false, "Gecko: a file one byte short is not ready")
        for p in packages {
            let h = try! FileHandle(forWritingTo: BCDGeckoFiles.file(root, p)); try! h.truncate(atOffset: UInt64(p.bytes)); try! h.close()
        }
        check(BCDGeckoFiles.ready(root), "Gecko: both files at their pinned size are ready")
        let line = BCDGeckoFiles.exportEnvironment(root: root, set: { exported[$0] = $1 })
        check(exported == ["XDG_CACHE_HOME": BCDGeckoFiles.cacheFolder(root).path] && line?.hasPrefix("[gecko]") == true, "Gecko: ready, only XDG_CACHE_HOME is exported", "\(exported)")
        try! FileManager.default.removeItem(at: BCDGeckoFiles.file(root, packages[1]))
        exported = [:]
        check(BCDGeckoFiles.exportEnvironment(root: root, set: { exported[$0] = $1 }) == nil && exported.isEmpty, "Gecko: one file missing, nothing is exported")

        // the model, with small stand-in packages served by the mock
        let bodyA = Data((0..<5000).map { UInt8($0 % 251) }), bodyB = Data((0..<7000).map { UInt8($0 % 241) })
        let small = [BCDGeckoPin.Package(arch: "x86", file: "wine-gecko-test-x86.msi", url: URL(string: "https://dl.winehq.org/wine/wine-gecko/test/a.msi")!, sha256: sha(bodyA), bytes: Int64(bodyA.count)),
                     BCDGeckoPin.Package(arch: "x86_64", file: "wine-gecko-test-x86_64.msi", url: URL(string: "https://dl.winehq.org/wine/wine-gecko/test/b.msi")!, sha256: sha(bodyB), bytes: Int64(bodyB.count))]
        Mock.routes["dl.winehq.org/wine/wine-gecko/test/a.msi"] = (200, bodyA, [:])
        Mock.routes["dl.winehq.org/wine/wine-gecko/test/b.msi"] = (200, bodyB, [:])
        let root2 = tempFolder("gecko2")
        let gecko = BCDGeckoModel(root: root2, packages: small)
        var geckoLog: [String] = []
        gecko.log = { geckoLog.append($0) }
        gecko.configuration = Mock.configuration()
        check(gecko.state == .missing && !gecko.isReady, "Gecko model: nothing downloaded at first")
        var reported: [(Int64, Int64)] = []
        let box = Reported()
        do { try await gecko.ensure(progress: { box.add($0, $1) }); reported = box.values } catch { check(false, "Gecko model: the download worked", "\(error)") }
        check(gecko.isReady && gecko.state == .installed && (try? Data(contentsOf: BCDGeckoFiles.file(root2, small[0]))) == bodyA
              && (try? Data(contentsOf: BCDGeckoFiles.file(root2, small[1]))) == bodyB, "Gecko model: both files are downloaded and kept")
        check(reported.last?.0 == Int64(bodyA.count + bodyB.count) && reported.last?.1 == Int64(bodyA.count + bodyB.count), "Gecko model: progress runs to the sum of both files", "\(reported.last ?? (0, 0))")
        check(geckoLog.allSatisfy { !$0.contains("?") && !$0.contains("/wine/wine-gecko/") }, "Gecko model: the log names hosts and sizes only", geckoLog.joined(separator: " | "))
        let before = Mock.seen.count
        try? await gecko.ensure()
        check(Mock.seen.count == before, "Gecko model: ready, ensure downloads nothing")
        gecko.remove()
        check(!gecko.isReady && gecko.state == .missing && !FileManager.default.fileExists(atPath: BCDGeckoFiles.cacheFolder(root2).path), "Gecko model: Remove deletes the files")
        Mock.routes["dl.winehq.org/wine/wine-gecko/test/b.msi"] = (200, Data(bodyB.reversed()), [:])
        do { try await gecko.ensure(); check(false, "Gecko model: a wrong file is refused") }
        catch { check((error as? BCDLauncherError)?.logReason == "checksum", "Gecko model: a file with the wrong SHA-256 is refused", "\(error)") }
        check(!FileManager.default.fileExists(atPath: BCDGeckoFiles.file(root2, small[1]).path) && !FileManager.default.fileExists(atPath: BCDGeckoFiles.file(root2, small[1]).path + ".part")
              && !gecko.isReady && BCDGeckoFiles.ready(root2, packages: [small[0]]), "Gecko model: …it leaves no copy of it, and the first file stays")
        Mock.routes["dl.winehq.org/wine/wine-gecko/test/b.msi"] = (200, bodyB, [:])
        Mock.redirects["dl.winehq.org/wine/wine-gecko/test/b.msi"] = "https://evil.example.net/b.msi"
        do { try await gecko.ensure(); check(false, "Gecko model: a redirect off WineHQ is refused") }
        catch { check((error as? BCDLauncherError)?.logReason == "redirected", "Gecko model: a redirect off WineHQ is refused", "\(error)") }
        Mock.redirects["dl.winehq.org/wine/wine-gecko/test/b.msi"] = nil
        gecko.install()
        // Up to 30 s (was 3 s): build 657 failed here on a loaded host (WindowServer at 4.6 cores), the download itself was fine.
        // Build 701 (2026-11-22, 12 checks at once): isReady reads the files on disk and turns true as soon as both have landed,
        // while the model publishes .installed a moment later, so waiting for isReady alone could end before the state did.
        // Wait for the whole condition the check asks for.
        for _ in 0..<3000 { if gecko.isReady && gecko.state == .installed { break }; try? await Task.sleep(nanoseconds: 10_000_000) }
        check(gecko.isReady && gecko.lastError == nil && gecko.state == .installed, "Gecko model: Settings' Download finishes the job after a failure")

        print(failed ? "DRIVER FAILED" : "DRIVER OK")
        exit(failed ? 1 : 0)
    }
}

final class Reported: @unchecked Sendable {
    private let lock = NSLock()
    private(set) var values: [(Int64, Int64)] = []
    func add(_ a: Int64, _ b: Int64) { lock.lock(); values.append((a, b)); lock.unlock() }
}
'''

with tempfile.TemporaryDirectory(prefix="bcd-launchers-") as tmp:
    tmp = Path(tmp)
    (tmp / "driver.swift").write_text(DRIVER)
    sources = [str(APP / n) for n in ("BCDLaunchers.swift", "BCDLauncherDownload.swift", "BCDGecko.swift")]
    build = subprocess.run([SWIFTC, "-parse-as-library", "-swift-version", "5", "-o", str(tmp / "driver"), *sources, str(tmp / "driver.swift")],
                           capture_output=True, text=True)
    check(build.returncode == 0, "the launcher and Gecko files compile on the host with the driver", build.stderr[-4000:])
    if build.returncode == 0:
        run = subprocess.run([str(tmp / "driver")], capture_output=True, text=True, timeout=300)
        out = run.stdout
        for line in out.splitlines():
            if line.startswith("FAIL"):
                check(False, line[5:])
        n_ok = sum(1 for line in out.splitlines() if line.startswith("ok "))
        check(run.returncode == 0 and "DRIVER OK" in out, f"the compiled checks all pass ({n_ok} checks)", (out + run.stderr)[-3000:])
        m = re.search(r"GECKO-PINS (\S+) (\S+) (\S+)", out)
        check(m is not None, "the driver printed Gecko's pins")
        if addons and m and all(pins.values()):
            check(m.group(1) == pins["version"], f"Gecko's version {m.group(1)} equals addons.c's GECKO_VERSION")
            check(m.group(2) == pins["x86"], "Gecko's x86 SHA-256 equals addons.c's GECKO_SHA")
            check(m.group(3) == pins["x86_64"], "Gecko's x86_64 SHA-256 equals addons.c's GECKO_SHA")


print("PASS: BCD launchers" if not failures else f"FAIL: {failures} check(s) failed")
sys.exit(1 if failures else 0)
