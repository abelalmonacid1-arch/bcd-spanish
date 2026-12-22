#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Test Wine's CFData string copy (cf_to_string in dlls/ntdll/unix/system.c) with Core Foundation on macOS."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
wine = Path(os.environ.get("WINE_SRC") or root / "wine")
path = "dlls/ntdll/unix/system.c"
workflow = (root / "build/obj/build-definition.txt").read_text()
assert "python3 tests/host/check-iokit-string.py" in workflow
if sys.platform != "darwin" or not (wine / path).is_file():
    print("CI wiring PASS. Native checks require macOS and the Wine source.")
    raise SystemExit(0)

patched = (wine / path).read_text()
assert "size_t length = MIN(CFDataGetLength(type_ref), buffer_size - 1);" in patched
start = patched.index("static void cf_to_string(")
end = patched.index("\n}\n", start) + 3
helper = patched[start:end]
fixture = r'''
#include <CoreFoundation/CoreFoundation.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define MIN(a, b) ((a) < (b) ? (a) : (b))
''' + helper + r'''
int main(void) {
    UInt8 input[256];
    memset(input, 'a', sizeof(input));
    for (size_t capacity = 1; capacity <= 128; capacity *= 2) {
        const size_t sizes[] = {0, capacity - 1, capacity, capacity + 1, sizeof(input)};
        for (size_t i = 0; i < sizeof(sizes) / sizeof(*sizes); ++i) {
            char output[129];
            memset(output, 'z', sizeof(output));
            cf_to_string(CFDataCreate(NULL, input, sizes[i]), output, capacity);
            const size_t used = MIN(sizes[i], capacity - 1);
            assert(strlen(output) == used);
            assert(!memcmp(output, input, used));
            assert(output[capacity] == 'z');
        }
    }
    char output[128];
    cf_to_string(CFSTR("Model"), output, sizeof(output));
    assert(!strcmp(output, "Model"));
    cf_to_string(NULL, output, sizeof(output));
    assert(!output[0]);
    puts("PASS: empty, exact-length and truncated CFData; CFString and missing property");
}
'''
with tempfile.TemporaryDirectory(prefix="bcd-iokit-string-") as temp:
    source, binary = Path(temp) / "property.c", Path(temp) / "property"
    source.write_text(fixture)
    subprocess.run(["xcrun", "--sdk", "macosx", "clang", str(source), "-framework", "CoreFoundation", "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
