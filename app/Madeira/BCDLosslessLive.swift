// SPDX-License-Identifier: GPL-3.0-only
// Copyright 2026 thebcd69 (BCD)
// Portions copyright 2026 The Porthole authors: code taken from https://github.com/tylerkaska112/Porthole (commit 99ec315:
// app/Sources/Core/LosslessScaling.swift) under GPL-3.0-or-later and modified for BCD in November 2026. See THIRD-PARTY-NOTICES.md.

import Foundation
import UIKit
import os

// Lossless Scaling frame generation, the part that touches Steam and files (the rules are in BCDLossless.swift).
// It checks the signed-in account's licence list, downloads Lossless Scaling from Steam with that account, keeps its `Lossless.dll`,
// and, for a game whose own line `lossless-scaling` asks for it, writes the frame generation's shaders into the prefix for
// the length of the session (C:\ProgramData\BCD\lsfg.bin) with the control file the engine reads. Nothing here runs for a game without
// that line, except removing those files if an earlier session left them. Engine-bound: the preview build leaves this file out.

/// The files: plain calls that any thread may make (a session's start runs on the launch worker).
enum BCDLosslessFiles {
    private static var fm: FileManager { FileManager.default }
    static var root: URL {
        let dir = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("LosslessScaling", isDirectory: true)
        try? fm.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }
    static var dllURL: URL { root.appendingPathComponent("Lossless.dll") }
    static var prefixFolder: URL { MadeiraDock.drive.appendingPathComponent(BCDLossless.folder, isDirectory: true) }
    static var shaderFileURL: URL { prefixFolder.appendingPathComponent(BCDLossless.shaderFile) }
    static var controlFileURL: URL { prefixFolder.appendingPathComponent(BCDLossless.controlFile) }
    static var statusFileURL: URL { prefixFolder.appendingPathComponent(BCDLossless.statusFile) }
    /// The shaders as Metal Shading Language, for a Vulkan game's driver (build 706); made at the session's start, gone at its end.
    static var mslFileURL: URL { prefixFolder.appendingPathComponent(BCDLosslessMSL.file) }

    static var fileBytes: Int? { (try? fm.attributesOfItem(atPath: dllURL.path)[.size] as? Int) ?? nil }
    static func removeSessionFiles() {
        try? fm.removeItem(at: shaderFileURL)
        try? fm.removeItem(at: mslFileURL)
        try? fm.removeItem(at: controlFileURL)
        try? fm.removeItem(at: statusFileURL)
    }

    /// Writes the frame generation's shaders for the game about to start. False when the file is not there or is a
    /// version without the shaders the passes need.
    static func prepareForGame() -> Bool {
        guard let dll = try? Data(contentsOf: dllURL), let box = BCDLosslessShaders.container(from: dll) else { return false }
        try? fm.createDirectory(at: prefixFolder, withIntermediateDirectories: true)
        do { try box.write(to: shaderFileURL, options: [.atomic]) } catch { return false }
        return true
    }

    static func write(_ control: BCDLossless.Control, hz: Int) {
        try? fm.createDirectory(at: prefixFolder, withIntermediateDirectories: true)
        try? control.text(hz: hz).write(to: controlFileURL, atomically: true, encoding: .utf8)
    }
}

/// The translator for a Vulkan game's driver (build 706): gl/libbcd-dxbc-msl.dylib, Wine's vkd3d-shader with BCD's additions
/// (LGPL-2.1-or-later; build/vkd3d-msl), turns the frame generation's DXBC shaders into Metal Shading Language on this device.
/// Loaded only when a `vulkan = kosmickrisp` game starts with Lossless Scaling on; one translation at a time (vkd3d keeps a little
/// state of its own). The shaders come from the person's own Lossless.dll.
enum BCDLosslessTranslator {
    private typealias Translate = @convention(c) (UnsafeRawPointer?, Int, UnsafeMutablePointer<UnsafeMutablePointer<CChar>?>?,
                                                  UnsafeMutablePointer<UInt32>?, UnsafeMutablePointer<UnsafeMutablePointer<CChar>?>?) -> Int32
    private typealias Free = @convention(c) (UnsafeMutableRawPointer?) -> Void
    private static let lock = NSLock()
    private static var functions: (Translate, Free)?

    static var path: String { Bundle.main.bundleURL.appendingPathComponent("gl/libbcd-dxbc-msl.dylib").path }

    private static func load() -> (Translate, Free)? {
        if let functions { return functions }
        guard let h = dlopen(path, RTLD_NOW | RTLD_LOCAL), let t = dlsym(h, "bcd_dxbc_to_msl"), let f = dlsym(h, "bcd_dxbc_free") else { return nil }
        functions = (unsafeBitCast(t, to: Translate.self), unsafeBitCast(f, to: Free.self))
        return functions
    }

    /// The driver's file (BCDLosslessMSL) made from DXMT's shader file: every shader translated. nil and why.
    static func driverFile(from container: Data) -> (file: Data?, words: String) {
        lock.lock(); defer { lock.unlock() }
        guard let blobs = BCDLosslessMSL.blobs(container: container) else { return (nil, "the shader file cannot be read") }
        guard let (translate, free) = load() else {
            return (nil, FileManager.default.fileExists(atPath: path) ? "the shader translator would not load" : "this build has no shader translator")
        }
        var shaders: [Int: (tg: [UInt32], msl: String)] = [:]
        for (id, blob) in blobs.sorted(by: { $0.key < $1.key }) {
            var msl: UnsafeMutablePointer<CChar>?
            var log: UnsafeMutablePointer<CChar>?
            var tg: [UInt32] = [0, 0, 0]
            let r = blob.withUnsafeBytes { raw in tg.withUnsafeMutableBufferPointer { translate(raw.baseAddress, raw.count, &msl, $0.baseAddress, &log) } }
            let note = log.map { String(cString: $0) } ?? ""
            defer { free(msl); free(log) }
            guard r == 0, let text = msl else {
                return (nil, "shader \(id) did not translate (\(r)\(note.isEmpty ? "" : ": " + note.split(whereSeparator: \.isNewline).prefix(2).joined(separator: " / ")))")
            }
            shaders[id] = (tg, String(cString: text))
        }
        return (BCDLosslessMSL.file(shaders), "\(shaders.count) shaders translated")
    }
}

/// Frames are being added in this session (read by ProMotionIntent from any thread; written on the main thread).
private var bcdLosslessGenerating = false

@MainActor
final class BCDLosslessLive: ObservableObject {
    static let shared = BCDLosslessLive()

    /// What Settings shows.
    @Published private(set) var busy: String?
    @Published private(set) var progress: Double?
    @Published private(set) var message: String?
    /// nil: not known yet (never checked, or signed out). true/false: what Steam's licence list said at the last check.
    @Published private(set) var owned: Bool?
    @Published private(set) var fileBytes: Int?
    /// What is set for the game that runs now.
    @Published private(set) var control = BCDLossless.Control()
    /// This session was started with the game's line on: the engine reads the control file.
    private(set) var live = false

    private let fm = FileManager.default

    private init() { reload() }

    // MARK: State

    var signedIn: Bool { SteamSignIn.isSignedIn }
    var installed: Bool { fileBytes != nil }

    var setup: BCDLossless.Setup {
        BCDLossless.Setup(signedIn: signedIn, owned: owned, installed: installed, busy: busy, progress: progress, message: message)
    }

    func reload() {
        fileBytes = BCDLosslessFiles.fileBytes
    }

    // MARK: The file

    /// Asks Steam, over the network, whether the signed-in account has a licence for Lossless Scaling.
    private func verify() async -> Bool {
        guard signedIn else { message = "Sign in to Steam first (Settings, Accounts)."; return false }
        busy = "Checking your Steam purchase\u{2026}"; message = nil
        defer { busy = nil }
        do {
            if try await SteamOwnedLibrary.shared.licenceNow(appID: UInt32(BCDLossless.appID)) {
                owned = true
                return true
            }
            owned = false
            message = "This Steam account does not own Lossless Scaling. Buy it on Steam, then check again."
            LogStore.shared.log("[lossless] Steam does not list Lossless Scaling on this account")
            return false
        } catch {
            message = "Checking your Steam purchase did not work: " + SteamSignIn.message(error)
            return false
        }
    }

    /// Downloads Lossless Scaling from Steam with the person's own account (Steam only releases the files to a licensed account), keeps
    /// only `Lossless.dll`, and deletes the rest.
    func download() async {
        guard busy == nil else { return }
        guard await verify() else { return }
        busy = "Downloading from Steam\u{2026}"; progress = 0; message = nil
        defer { busy = nil; progress = nil }
        let work = BCDLosslessFiles.root.appendingPathComponent("download", isDirectory: true)
        try? fm.removeItem(at: work)
        defer { try? fm.removeItem(at: work) }
        do {
            try fm.createDirectory(at: work, withIntermediateDirectories: true)
            let folder = try await SteamOwnedLibrary.shared.downloadForApp(appID: UInt32(BCDLossless.appID), steamApps: work) { [weak self] p in
                self?.progress = p.totalBytes > 0 ? min(1, Double(p.doneBytes) / Double(p.totalBytes)) : nil
                self?.busy = p.phase == .finishing ? "Finishing\u{2026}" : "Downloading from Steam\u{2026}"
            }
            guard let dll = fm.enumerator(at: folder, includingPropertiesForKeys: nil)?.compactMap({ $0 as? URL }).first(where: { $0.lastPathComponent.lowercased() == "lossless.dll" }),
                  let data = try? Data(contentsOf: dll), data.count > 1024 else {
                message = "The download finished but Lossless.dll was not in it."
                return
            }
            guard BCDLosslessShaders.container(from: data) != nil else {
                message = "This version of Lossless Scaling does not have the frame generation shaders BCD knows (LSFG 3.1)."
                return
            }
            try data.write(to: BCDLosslessFiles.dllURL, options: [.atomic])
            LogStore.shared.log("[lossless] Lossless.dll stored on this device: \(data.count) bytes")
            reload()
        } catch is CancellationError {
            message = "Cancelled."
        } catch {
            message = "Downloading Lossless Scaling did not work: " + SteamSignIn.message(error)
        }
    }

    /// Removes the stored file (and anything a session left in the prefix).
    func remove() {
        try? fm.removeItem(at: BCDLosslessFiles.dllURL)
        try? fm.removeItem(at: BCDLosslessFiles.root.appendingPathComponent("download", isDirectory: true))
        BCDLosslessFiles.removeSessionFiles()
        reload()
    }

    // MARK: For a running game

    /// A session is about to start (ContentView's launch worker, before Wine's environment is built). With the game's line
    /// `lossless-scaling` (or Settings' line for every game) and a valid setup, the shaders and a fresh control file go into the prefix
    /// and the engine is told where they are; the line for the log is returned. Without the line nothing is exported, anything an
    /// earlier session left in the prefix is removed, and nil is returned.
    nonisolated static func launch() -> String? {
        BCDLosslessFiles.removeSessionFiles()
        unsetenv("MADEIRA_LSFG_CTL")
        unsetenv("MADEIRA_LSFG_SHADERS")
        unsetenv("MADEIRA_LSFG_HOST_CTL")
        unsetenv("MADEIRA_LSFG_HOST_MSL")
        guard let generated = BCDLossless.generated(MadeiraConfig.gameValue(BCDLossless.key) ?? MadeiraConfig.get(BCDLossless.key)) else { return nil }
        guard BCDLosslessFiles.prepareForGame() else {
            let setup = BCDLossless.Setup(signedIn: SteamSignIn.isSignedIn, installed: BCDLosslessFiles.fileBytes != nil)
            return "[lossless] this game asks for Lossless Scaling frame generation, but it is not ready (\(setup.installed ? "its shaders cannot be written" : setup.words)): off for this session"
        }
        let quality = (MadeiraConfig.gameValue(BCDLossless.qualityKey) ?? MadeiraConfig.get(BCDLossless.qualityKey)) == "1"
        let flow = BCDLossless.flow(MadeiraConfig.gameValue(BCDLossless.flowKey) ?? MadeiraConfig.get(BCDLossless.flowKey))
        let start = BCDLossless.Control(enabled: true, generated: generated, flow: flow, force: false, measure: false, performance: !quality)
        let hz = ProMotionIntent.panelMaxFPS
        BCDLosslessFiles.write(start, hz: hz)
        setenv("MADEIRA_LSFG_CTL", BCDLossless.windowsControlPath, 1)
        setenv("MADEIRA_LSFG_SHADERS", BCDLossless.windowsShaderPath, 1)
        // A 64-bit game's Direct3D 11 library with the passes is BCD's source build (tools/build-d3d11-dll.sh); a 32-bit game's has them.
        setenv("MADEIRA_D3D11_SRC", "1", 1)
        // A Vulkan game through KosmicKrisp (build 706): the driver's own present makes the frames (playport patch 0036,
        // wsi_common_metal_lsfg.m) from the shaders translated here, and reads the same control file by its path on this device.
        // A Direct3D game's frames go through DXMT as before; nothing below runs for it.
        var vulkan = ""
        if MadeiraConfig.gameValue(BCDVTInterp.vulkanKey) == BCDVTInterp.kosmickrispValue {
            let t0 = Date()
            let (file, words) = (try? Data(contentsOf: BCDLosslessFiles.shaderFileURL)).map { BCDLosslessTranslator.driverFile(from: $0) }
                ?? (nil, "the shader file cannot be read")
            if let file, (try? file.write(to: BCDLosslessFiles.mslFileURL, options: [.atomic])) != nil {
                setenv("MADEIRA_LSFG_HOST_CTL", BCDLosslessFiles.controlFileURL.path, 1)
                setenv("MADEIRA_LSFG_HOST_MSL", BCDLosslessFiles.mslFileURL.path, 1)
                vulkan = "; KosmicKrisp's present makes them for this Vulkan game (\(words) in \(Int(Date().timeIntervalSince(t0) * 1000)) ms)"
            } else {
                vulkan = "; KosmicKrisp's present cannot make them for this Vulkan game: \(words)"
            }
        }
        // One frame generator at a time: MetalFX's stays off for this session (the app's switch wins over the game's line).
        _ = madeira_fgl_set(0)
        madeira_lsfg_set_shown(Int32(generated + 1))
        DispatchQueue.main.async { MainActor.assumeIsolated { shared.sessionStarted(start) } }
        return "[lossless] Lossless Scaling frame generation on for this session: \(generated) added per frame, flow 1/\(flow), \(quality ? "quality" : "lighter") passes; "
            + "control file \(BCDLossless.windowsControlPath); MADEIRA_D3D11_SRC=1; MetalFX frame generation off; the frame-rate limit counts every frame shown" + vulkan
    }

    private func sessionStarted(_ start: BCDLossless.Control) {
        live = true
        control = start
        bcdLosslessGenerating = start.enabled
        ProMotionIntent.apply(mode: madeira_get_vsync_locked())   // the screen's top rate while frames are added
    }

    /// The screen is held at its top rate while frames are added. ProMotionIntent asks.
    nonisolated static var holdsPanel: Bool { bcdLosslessGenerating }

    /// Changes the setting of the running game (the in-game menu). Only a session that was started with the game's line can.
    func apply(_ new: BCDLossless.Control) {
        guard live else { return }
        var next = new
        if next.enabled, !fm.fileExists(atPath: BCDLosslessFiles.shaderFileURL.path), !BCDLosslessFiles.prepareForGame() { next.enabled = false }
        control = next
        BCDLosslessFiles.write(next, hz: ProMotionIntent.panelMaxFPS)
        bcdLosslessGenerating = next.enabled
        madeira_lsfg_set_shown(next.enabled && !next.measure ? Int32(next.generated + 1) : 1)
        ProMotionIntent.apply(mode: madeira_get_vsync_locked())
        LogStore.shared.log("[lossless] menu: \(next.enabled ? "on, \(next.generated) added" : "off"), flow 1/\(next.flow), \(next.performance ? "lighter" : "quality") passes"
                            + (next.force ? ", always" : "") + (next.measure ? ", measure only" : ""))
    }

    /// What the engine said last (state, game, generated, cost, message ...). Empty when it has said nothing.
    func engineStatus() -> [String: String] {
        guard live, let text = try? String(contentsOf: BCDLosslessFiles.statusFileURL, encoding: .utf8) else { return [:] }
        return BCDLossless.parse(status: text)
    }

    /// The game is over: the shaders and the control files do not stay in the prefix.
    func sessionEnded() {
        BCDLosslessFiles.removeSessionFiles()
        guard live else { return }
        live = false
        control = BCDLossless.Control()
        bcdLosslessGenerating = false
        madeira_lsfg_set_shown(1)
        _ = madeira_fgl_set(-1)
    }
}
