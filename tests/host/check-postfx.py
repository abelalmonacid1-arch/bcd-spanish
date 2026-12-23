#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Compile and run the Post-FX Swift model with its .cube 3D LUT parser (BCDPostFX.swift), and the Metal engine (BCDPostFXEngine.m)."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

R = Path(__file__).resolve().parents[2]
APP = R / "app/Madeira"

failures = []


def check(what, cond, detail=""):
    print(("PASS: " if cond else "FAIL: ") + what + (("\n      " + str(detail)[-1200:]) if (detail and not cond) else ""))
    if not cond:
        failures.append(what)
    return cond


# 1. Pure Swift model + .cube parser tests.
swift = shutil.which("swiftc")
if not swift:
    check("swiftc is available", False)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-postfx-swift-") as tmp:
        t = Path(tmp)
        (t / "stubs.swift").write_text("""import Foundation
enum BCDSessionTone: Equatable { case normal, soft, good, warm, hot }
struct BCDChoice: Identifiable, Equatable { var id: String; var title: String }
struct BCDMenuRow: Identifiable, Equatable {
    enum Kind: Equatable { case toggle(Bool); case choice([BCDChoice], selected: String); case note(BCDSessionTone) }
    var id: String; var title: String; var detail: String? = nil; var symbol: String? = nil; var kind: Kind
}
struct BCDMenuSection: Identifiable, Equatable { var id: String; var title: String? = nil; var rows: [BCDMenuRow] }
""")
        shutil.copy(R / "tests/host/bcd_postfx_checks.swift", t / "checks.swift")
        r = subprocess.run([swift, "-swift-version", "5", "-o", str(t / "run"), str(t / "checks.swift"), str(t / "stubs.swift"),
                            str(APP / "BCDPostFX.swift")], capture_output=True, text=True)
        if check("BCDPostFX.swift and harness compile", r.returncode == 0, r.stderr):
            run = subprocess.run([str(t / "run")], capture_output=True, text=True)
            print(run.stdout, end="")
            check("BCDPostFX Swift checks pass", run.returncode == 0 and "ALL PASS" in run.stdout, run.stderr)

# 2. Metal Objective-C engine compilation + GPU shader compile, encode & MoltenVK proxy tests under ARC.
clang = shutil.which("clang")
if not clang:
    check("clang is available", False)
else:
    with tempfile.TemporaryDirectory(prefix="bcd-postfx-metal-") as tmp:
        t = Path(tmp)
        harness = t / "metal_test.m"
        harness.write_text(r'''
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "BCDPostFXEngine.h"

int main(void) {
    @autoreleasepool {
        // Off by default (zero-touch).
        assert(bcd_postfx_is_active() == 0);

        BCDPostFXParams p;
        memset(&p, 0, sizeof p);
        p.enabled = 1;
        p.gamma = 1.0f;
        bcd_postfx_set_params(&p);
        assert(bcd_postfx_is_active() == 0);   // neutral parameters stay inactive

        p.sharpen = 0.55f;
        p.vibrance = 0.35f;
        p.bloom = 0.25f;
        p.vignette = 0.30f;
        p.crt = 0.20f;
        p.fxaa = 1;
        p.lut_strength = 1.0f;
        bcd_postfx_set_params(&p);
        assert(bcd_postfx_is_active() == 1);

        // Upload 2x2x2 identity LUT.
        uint8_t lut[32];
        for (int b = 0; b < 2; b++)
            for (int g = 0; g < 2; g++)
                for (int r = 0; r < 2; r++) {
                    int idx = (b * 4 + g * 2 + r) * 4;
                    lut[idx + 0] = (uint8_t)(r * 255);
                    lut[idx + 1] = (uint8_t)(g * 255);
                    lut[idx + 2] = (uint8_t)(b * 255);
                    lut[idx + 3] = 255;
                }
        bcd_postfx_set_lut(2, lut, 0, 0, 0, 1, 1, 1);

        id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
        if (dev) {
            id<MTLCommandQueue> q = [dev newCommandQueue];
            MTLTextureDescriptor *sd = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                                                        width:64 height:64 mipmapped:NO];
            sd.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget;
            sd.storageMode = MTLStorageModePrivate;
            id<MTLTexture> src = [dev newTextureWithDescriptor:sd];
            id<MTLTexture> dst = [dev newTextureWithDescriptor:sd];
            id<MTLCommandBuffer> cb = [q commandBuffer];
            int ok0 = bcd_postfx_encode((__bridge void *)cb, (__bridge void *)src, (__bridge void *)dst, 0);
            int ok1 = bcd_postfx_encode((__bridge void *)cb, (__bridge void *)src, (__bridge void *)dst, 1);
            assert(ok0 == 1 && ok1 == 1);
            // Same texture refusal.
            assert(bcd_postfx_encode((__bridge void *)cb, (__bridge void *)src, (__bridge void *)src, 0) == 0);
            // Missing ShaderRead refusal (defensive fallback).
            MTLTextureDescriptor *rtDesc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                                                              width:64 height:64 mipmapped:NO];
            rtDesc.usage = MTLTextureUsageRenderTarget;
            rtDesc.storageMode = MTLStorageModePrivate;
            id<MTLTexture> rtOnly = [dev newTextureWithDescriptor:rtDesc];
            assert(bcd_postfx_encode((__bridge void *)cb, (__bridge void *)rtOnly, (__bridge void *)dst, 0) == 0);

            // MoltenVK stand-in drawable proxy test: unregistered layer returns native; registered + armed returns proxy;
            // releasing unpresented proxies frees slots without deadlock; scheduled handler present hands off to queue.
            CAMetalLayer *vkLayer = [CAMetalLayer layer];
            vkLayer.device = dev;
            vkLayer.pixelFormat = MTLPixelFormatBGRA8Unorm;
            vkLayer.drawableSize = CGSizeMake(128, 128);
            bcd_postfx_vulkan_arm(1);
            // Unregistered layer -> not intercepted (nextDrawable is native CAMetalLayer).
            assert([vkLayer nextDrawable] != nil);

            bcd_postfx_register_vulkan_layer((__bridge void *)vkLayer);
            for (int k = 0; k < 5; k++) {
                @autoreleasepool {
                    id<CAMetalDrawable> d = [vkLayer nextDrawable];
                    assert(d != nil);
                    assert([NSStringFromClass([d class]) isEqualToString:@"BCDPostFXDrawableProxy"]);
                    assert((d.texture.usage & MTLTextureUsageShaderRead) != 0);
                    if (k == 4) {
                        id<MTLCommandBuffer> vkcb = [q commandBuffer];
                        MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor renderPassDescriptor];
                        rp.colorAttachments[0].texture = d.texture;
                        rp.colorAttachments[0].loadAction = MTLLoadActionClear;
                        rp.colorAttachments[0].storeAction = MTLStoreActionStore;
                        id<MTLRenderCommandEncoder> enc = [vkcb renderCommandEncoderWithDescriptor:rp];
                        [enc endEncoding];
                        [vkcb addScheduledHandler:^(id<MTLCommandBuffer> mcb) {
                            (void)mcb;
                            [d present];
                        }];
                        [vkcb commit];
                        [vkcb waitUntilCompleted];
                    }
                    // Iterations 0..3 drop d unpresented -> dealloc frees stand-in slot cleanly.
                }
            }
            // Disarming or turning Post-FX Off returns native drawable cleanly.
            bcd_postfx_vulkan_arm(0);
            id<CAMetalDrawable> nativeD = [vkLayer nextDrawable];
            assert(nativeD != nil && ![NSStringFromClass([nativeD class]) isEqualToString:@"BCDPostFXDrawableProxy"]);
            bcd_postfx_unregister_vulkan_layer((__bridge void *)vkLayer);
        }

        bcd_postfx_reset();
        assert(bcd_postfx_is_active() == 0);
        puts("METAL_POSTFX_OK");
    }
    return 0;
}
''')
        r = subprocess.run([clang, "-fobjc-arc", "-DBCD_POSTFX_TEST_ALLOW_ANY_CALLER",
                            "-Wall", "-Wextra", "-Werror", "-Wno-deprecated-declarations",
                            "-I", str(APP), str(harness), str(APP / "BCDPostFXEngine.m"),
                            "-framework", "Foundation", "-framework", "Metal", "-framework", "QuartzCore",
                            "-o", str(t / "metal_test")], capture_output=True, text=True)
        if check("BCDPostFXEngine.m compiles warning-free under ARC with Metal/QuartzCore", r.returncode == 0, r.stderr):
            run = subprocess.run([str(t / "metal_test")], capture_output=True, text=True)
            check("BCDPostFXEngine encodes Metal passes, LUTs & MoltenVK proxy cleanly",
                  run.returncode == 0 and "METAL_POSTFX_OK" in run.stdout, run.stdout + run.stderr)


print("FAILED: postfx" if failures else "PASS: postfx")
sys.exit(1 if failures else 0)
