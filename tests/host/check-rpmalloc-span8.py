#!/usr/bin/env python3
"""Exercise real rpmalloc; contrast the old arena geometry with the coherent 4 MiB spans of the ARM64EC module.

The old geometry is FEX/External/rpmalloc's rpmalloc.c (16 MiB spans); the 4 MiB spans are in External/rpmalloc of the ARM64EC
module source (build/src/fex-xtajit64, build/pins.txt).
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
source = root / "FEX/External/rpmalloc/rpmalloc/rpmalloc.c"
assert source.is_file(), "initialize FEX/External/rpmalloc at its pinned revision first"
span4_source = root / "build/src/fex-xtajit64/External/rpmalloc/rpmalloc/rpmalloc.c"
original = source.read_text()
span4 = span4_source.read_text()
assert "madeira-bcd: coherent 4 MiB spans" in span4 and "coherent 8 MiB" not in span4
for text in (
    "#define LARGE_BLOCK_SIZE_LIMIT (7 * 512 * 1024)",
    "#define LARGE_SIZE_CLASS_COUNT 15",
    "#define LARGE_PAGE_SIZE_SHIFT 22",
    'static const char ios_span4_marker[] __attribute__((used)) = "rpmalloc-span4 madeira-bcd";\n#define SPAN_SIZE (4 * 1024 * 1024)',
):
    assert span4.count(text) == 1, text

workflow = (root / 'build/obj/build-definition.txt').read_text()
assert 'python3 tests/host/check-rpmalloc-span8.py' in workflow

with tempfile.TemporaryDirectory(prefix="rpmalloc-span8-") as directory:
    temp = Path(directory)
    # Apple's compiler-rt may not support LeakSanitizer. ASan/UBSan and the
    # allocator's own zero-live-mappings assertion still run on every host.
    leaks = '0' if sys.platform == 'darwin' else '1'
    env = dict(os.environ, ASAN_OPTIONS=f"detect_leaks={leaks}", UBSAN_OPTIONS="halt_on_error=1")
    cc = os.environ.get("CC", "cc")
    for name, text, origin in (("original", original, source), ("span4", span4, span4_source)):
        for header in ("rpmalloc.h", "malloc.c"):
            (temp / header).write_bytes(origin.with_name(header).read_bytes())
        unit = temp / "rpmalloc.c"
        unit.write_text(text)
        # The ordinary platform's spans, large pages and class ceiling remain
        # identical. Preprocessing also validates both sides of the new guards.
        macros = subprocess.check_output([cc, "-E", "-dM", "-I", str(temp), str(unit)], text=True)
        for definition in (
            "#define SPAN_SIZE (256 * 1024 * 1024)",
            "#define LARGE_PAGE_SIZE_SHIFT 26",
            "#define LARGE_SIZE_CLASS_COUNT 20",
            "#define LARGE_BLOCK_SIZE_LIMIT (8 * 1024 * 1024)",
        ):
            assert definition in macros, definition
        binary = temp / name
        subprocess.run([
            cc, "-std=gnu11", "-O1", "-g", "-DFEX_IOS_HOST",
            "-DRPMALLOC_FIRST_CLASS_HEAPS=1", "-DENABLE_DECOMMIT=1", "-DENABLE_OVERRIDE=0",
            "-DENABLE_ASSERTS=1", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
            "-Wno-unused-function", "-I", str(temp),
            str(root / "tests/host/rpmalloc-span8-fixture.c"), "-pthread", "-o", str(binary),
        ], check=True)
        mode = str({'original': 0, 'span8': 1, 'span4': 2}[name])
        subprocess.run([str(binary), "12", mode, "geometry"], env=env, check=True)
        subprocess.run([str(binary), "12", mode, "pressure"], env=env, check=True)
        if name != "original":
            subprocess.run([str(binary), "12", mode, "late_pressure"], env=env, check=True)
            for gib in ("4", "8", "16"):
                subprocess.run([str(binary), gib, mode, "geometry"], env=env, check=True)
        # Exercise macOS's fresh-mapping/alignment path and Apple Silicon's
        # 16 KiB allocation-page size on Linux too, including the old baseline.
        portable = temp / f'{name}-portable-16k'
        subprocess.run([
            cc, '-std=gnu11', '-O1', '-g', '-DFEX_IOS_HOST', '-DRPMALLOC_TEST_PORTABLE_MAP',
            '-DRPMALLOC_TEST_PAGE_SIZE=16384',
            '-DRPMALLOC_FIRST_CLASS_HEAPS=1', '-DENABLE_DECOMMIT=1', '-DENABLE_OVERRIDE=0',
            '-DENABLE_ASSERTS=1', '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
            '-Wno-unused-function', '-I', str(temp),
            str(root / 'tests/host/rpmalloc-span8-fixture.c'), '-pthread', '-o', str(portable),
        ], check=True)
        subprocess.run([str(portable), '12', mode, 'geometry'], env=env, check=True)
    assert source.read_text() == original and span4_source.read_text() == span4, "host tests must not edit the sources"

print("PASS: 4 MiB span geometry in the source, actual allocator boundaries and arena pressure, non-iOS geometry preserved")
