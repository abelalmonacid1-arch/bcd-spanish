// SPDX-License-Identifier: GPL-3.0-only
// Copyright 2026 thebcd69 (BCD)
// BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.

import Foundation
import SwiftUI

/// Settings › JIT on sample data, for the preview app. Variants (-BCDTab settings-jit-<variant>):
/// none (paired, JIT on), "error" (StikDebug, with a connection error), "lc" (inside
/// LiveContainer: StikDebug unseen, so Automatic would pick Built-in; JIT switched on outside BCD), "lc-ready" and "lc-off"
/// (inside LiveContainer with its Helper Process Support ready, or switched off).
@MainActor final class BCDPreviewJITBackend: BCDJITBackend {
    @Published private(set) var state: BCDJITSectionState

    init(variant: String) {
        switch variant {
        case "error":
            var s = BCDJITSectionState(platform: BCDJITPlatform(osMajor: 27, osMinor: 1))
            s.now = .off
            s.method = .automatic
            s.resolved = .stikDebug
            s.stikDebugFound = true
            s.pairingFile = .imported
            s.localDevVPNInstalled = true
            s.error = "BCD couldn't reach this iPhone. Check the local connection in Settings › JIT and try again."
            s.fixes = [.connectVPN]
            s.setupAvailable = true
            s.shortcutOn = true
            state = s
        case "lc":
            var s = BCDJITSectionState(platform: BCDJITPlatform(osMajor: 27, osMinor: 1, inLiveContainer: true))
            s.now = .enableAgain
            s.method = .automatic
            s.resolved = .builtIn
            state = s
        case "lc-ready", "lc-off":
            // Inside LiveContainer: its Helper Process Support starts BCD's helper ("lc-ready"), or the switch is off ("lc-off").
            let ready = variant == "lc-ready"
            var s = BCDJITSectionState(platform: BCDJITPlatform(osMajor: 27, osMinor: 0, inLiveContainer: true,
                                                                lcHelper: ready ? .ready : .switchOff))
            s.now = .off
            s.method = ready ? .builtIn : .automatic
            s.resolved = ready ? .builtIn : .stikDebug
            s.stikDebugFound = true
            s.pairingFile = ready ? .pairedHere : .none
            s.localRouteDetected = true
            s.setupAvailable = true
            state = s
        case "alternate-route":
            var s = BCDJITSectionState(platform: BCDJITPlatform(osMajor: 27, osMinor: 2))
            s.resolved = .builtIn
            s.pairingFile = .pairedHere
            s.localDevVPNInstalled = false
            s.localRouteDetected = true
            s.probe = .answered
            s.shortcutOn = true
            state = s
        case "wireguard":
            var s = BCDJITSectionState(platform: BCDJITPlatform(osMajor: 27, osMinor: 2))
            s.now = .off
            s.method = .builtIn
            s.resolved = .builtIn
            s.pairingFile = .pairedHere
            s.localDevVPNInstalled = false
            s.localRouteDetected = true
            s.wireGuardOn = true
            s.wireGuardRunning = true
            s.probe = .answered
            state = s
        default:
            var s = BCDJITSectionState(platform: BCDJITPlatform(osMajor: 27, osMinor: 0))
            s.now = .on
            s.method = .builtIn
            s.resolved = .builtIn
            s.stikDebugFound = true
            s.pairingFile = .pairedHere
            s.localRouteDetected = true
            s.localDevVPNInstalled = true
            s.probe = .answered
            s.shortcutOn = true
            s.shortcutCopy = Bundle.main.bundleURL.appendingPathComponent("JIT.shortcut")
            s.message = "The built-in helper has attached."
            s.setupAvailable = true
            s.txm = true
            state = s
        }
    }

    func refresh() {}
    func enableJIT() {
        state.error = nil
        state.fixes = []
        state.now = .on
        state.message = "Sample: JIT is on."
    }
    func choose(_ method: BCDJITMethodChoice) {
        state.method = method
        state.resolved = method == .automatic ? (state.stikDebugFound ? .stikDebug : .builtIn) : method
    }
    func importPairingFile(_ url: URL) { state.pairingFile = .imported }
    func pairingImportFailed(_ message: String) {}
    func enableWithBuiltIn() { enableJIT() }
    func startPairing() { state.pairing = .code("482 913") }
    func stopPairing() { state.pairing = .idle }
    func checkSetup() { state.message = "Sample: the connection works and the disk image is ready." }
    func clearDiskImageCache() {}
    func openLocalDevVPN() {
        if state.localDevVPNInstalled == true { state.localRouteDetected = true }
    }
    func testConnection() { state.probe = state.localRouteDetected ? .answered : .noAnswer }
    func setWireGuardLoopback(_ on: Bool) {
        state.wireGuardOn = on
        state.wireGuardRunning = on
        state.wireGuardPortBusy = false
    }
    func wireGuardConfigURL() -> URL? { Bundle.main.bundleURL.appendingPathComponent("BCD-Loopback.conf") }
    func setShortcut(_ on: Bool) { state.shortcutOn = on }
    func addShortcut() {}
    func runShortcut() { state.localRouteDetected = true }
    func runSetup() {}
}
