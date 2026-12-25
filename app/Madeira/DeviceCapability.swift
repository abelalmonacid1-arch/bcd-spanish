// SPDX-License-Identifier: GPL-3.0-only
// Copyright 2026 thebcd69 (BCD)
// BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
//
//  DeviceCapability.swift
//
//  What this device's GPU is, logged at start-up.

import Foundation
import Metal

enum DeviceCapability {
    private static let gpu: MTLDevice? = MTLCreateSystemDefaultDevice()

    /// The highest Apple GPU family this device supports ("apple3" ... "apple10").
    static var family: String {
        guard let gpu else { return "none" }
        for raw in stride(from: 1010, through: 1001, by: -1) {
            if let f = MTLGPUFamily(rawValue: raw), gpu.supportsFamily(f) { return "apple\(raw - 1000)" }
        }
        return "unknown"
    }

    /// Once per app run, after DeviceDiagnostics.logStartup.
    static func logStartup() {
        LogStore.shared.log("[device] gpu=\"\(gpu?.name ?? "none")\" family=\(family)"
            + " argument-buffers=tier\(gpu?.argumentBuffersSupport == .tier1 ? 1 : 2)"
            + " mesh=\(gpu?.supportsFamily(.apple7) == false ? 0 : 1)"
            + " bc=\(gpu?.supportsBCTextureCompression == true ? 1 : 0)"
            + " atomics64=\(gpu?.supportsFamily(.apple9) == true ? 1 : 0)")
    }
}
