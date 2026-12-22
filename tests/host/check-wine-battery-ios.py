#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Check that Wine's fill_battery_state() returns STATUS_NOT_IMPLEMENTED on iOS and guards NULL CoreFoundation
properties (wine/dlls/ntdll/unix/system.c), and that the function compiles and runs on the host."""

from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
wine = root / "wine"
workflow = (root / "build/obj/build-definition.txt").read_text()
assert "python3 tests/host/check-wine-battery-ios.py" in workflow

once = (wine / "dlls/ntdll/unix/system.c").read_text()
assert "# include <TargetConditionals.h>\n# include <IOKit/ps/IOPowerSources.h>\n" in once
assert "madeira-bcd (DQH5TE, Spider-Man Launcher 32-bit WPF)" in once
assert "TARGET_OS_IPHONE" in once and "return STATUS_NOT_IMPLEMENTED;" in once
assert "CFArrayRef sources = blob ? IOPSCopyPowerSourcesList( blob ) : NULL;" in once
assert "is_internal = (prop && CFGetTypeID( prop ) == CFStringGetTypeID()) ? !CFStringCompare( prop, CFSTR(kIOPSInternalType), 0 ) : FALSE;" in once
assert "is_charging = (prop && CFGetTypeID( prop ) == CFBooleanGetTypeID()) ? CFBooleanGetValue( prop ) : FALSE;" in once

if sys.platform != "darwin":
    print("Source PASS. CoreFoundation compile check requires macOS.")
    sys.exit(0)

apple_block = once.rindex("#elif defined(__APPLE__)")
start = once.index("static NTSTATUS fill_battery_state( SYSTEM_BATTERY_STATE *bs )", apple_block)
end = once.index("\n}\n", start) + 3
fn_body = once[start:end]

with tempfile.TemporaryDirectory(prefix="bcd-battery-ios-") as tmp:
    c_file = Path(tmp) / "bat.c"
    c_file.write_text(r'''
#include <TargetConditionals.h>
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/ps/IOPowerSources.h>
#include <IOKit/ps/IOPSKeys.h>
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
typedef int NTSTATUS;
typedef int BOOLEAN;
typedef uint32_t ULONG;
#ifndef FALSE
#define FALSE 0
#define TRUE 1
#endif
#define STATUS_SUCCESS 0
#define STATUS_ACCESS_DENIED ((NTSTATUS)0xC0000022)
#define STATUS_NOT_IMPLEMENTED ((NTSTATUS)0xC0000002)
#define FIXME(...) ((void)0)
typedef struct {
    BOOLEAN AcOnLine, BatteryPresent, Charging, Discharging;
    uint32_t MaxCapacity, RemainingCapacity, Rate, EstimatedTime, DefaultAlert1, DefaultAlert2;
} SYSTEM_BATTERY_STATE;
''' + fn_body + r'''
int main(void) {
    SYSTEM_BATTERY_STATE bs = {0};
#if defined(TARGET_OS_IPHONE) && TARGET_OS_IPHONE
    assert(fill_battery_state(&bs) == STATUS_NOT_IMPLEMENTED);
#else
    (void)fill_battery_state(&bs);
#endif
    puts("PASS: fill_battery_state compiles cleanly with iOS and NULL guards");
    return 0;
}
''')
    exe = Path(tmp) / "bat"
    cc = subprocess.run(["cc", "-O2", "-framework", "CoreFoundation", "-framework", "IOKit", str(c_file), "-o", str(exe)],
                        capture_output=True, text=True)
    assert cc.returncode == 0, cc.stderr
    res = subprocess.run([str(exe)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    print(res.stdout, end="")
