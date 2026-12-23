#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""BCD's H.264 and AAC decoder transforms (build/ntdll-unix/winegstreamer_h264_ios.c) for Windows' decoder MFTs
(msmpeg2vdec, msauddecmft; PUKEY GODDESS SHOT TRICK's Electra movies, 2026-12-10).

Compiles the production winegstreamer_unixlib_ios.c under ASan/UBSan against Wine's generated headers and the host FFmpeg of
check-wmv-asf.py, with stub VideoToolbox / AudioToolbox backends of wg_parser_backend_ios.h's shape, and drives the unix entries:
  H.264: the support check's create; Annex B parameter sets become the backend's avcC; slices (not SPS/PPS/AUD) become one
  4-byte length-prefixed access unit; a slice before SPS/PPS and a sample that is neither Annex B nor length-prefixed are dropped;
  the first picture of another size than the output type is MF_E_TRANSFORM_STREAM_CHANGE, get_output_type then has its size and
  apertures, and after set_output_type the picture is read (NV12 copy, I420 split); back-pressure, buffer too small, time stamps,
  a late picture (dropped, one more held back), drain, flush and destroy release every picture.
  AAC: RAW_AAC1 with its config; a decoder that holds the first packet back still gives each block the right time; float32 and
  16-bit output; a short buffer reads the block in parts; HE-AAC payload 0 without a config (the support check) is created; ADTS
  makes its config from the first header; a payload type that is not raw or ADTS is refused.
SKIP when no configured Wine tree or host FFmpeg is found (set MADEIRA_WINE_SRC / MADEIRA_WINE_BUILD as for check-wmv-asf.py).
"""
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
ok = True


def check(what, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + what)
    ok = ok and bool(cond)


ntdll_unix = root / "build/ntdll-unix"

wine = Path(os.environ.get("MADEIRA_WINE_SRC") or (root / "wine"))
wine_build = Path(os.environ.get("MADEIRA_WINE_BUILD") or (wine / "build-macos"))
if not (wine_build / "include/config.h").exists():
    print("SKIP the harness: %s is missing (point MADEIRA_WINE_BUILD / MADEIRA_WINE_SRC at a configured Wine tree)"
          % (wine_build / "include/config.h"))
    sys.exit(0)

# The host FFmpeg of check-wmv-asf.py (same flags, same cache key).
FLAGS = [
    "--disable-everything", "--disable-autodetect", "--disable-gpl", "--disable-nonfree", "--disable-version3",
    "--enable-decoder=wmav1,wmav2,wmapro,wmalossless,xma1,xma2",
    "--enable-decoder=mp1,mp2,mp3", "--enable-decoder=pcm_u8,pcm_s16le,pcm_s24le,pcm_s32le,pcm_f32le,pcm_f64le",
    "--enable-decoder=wmv1,wmv2,wmv3,vc1",
    "--enable-demuxer=mp3,wav,mov,asf", "--enable-parser=mpegaudio",
    "--enable-encoder=wmv1,wmv2,wmav2", "--enable-muxer=asf",
    "--disable-programs", "--disable-doc", "--disable-network", "--disable-avdevice", "--disable-swscale",
    "--disable-avfilter", "--disable-postproc", "--enable-avformat", "--enable-avcodec", "--enable-swresample",
    "--disable-asm", "--disable-shared", "--enable-static", "--enable-pic", "--disable-debug",
]
prefix = os.environ.get("MADEIRA_HOST_FFMPEG") or str(
    Path.home() / ".cache/madeira-host-ffmpeg" / ("7.1.5-" + hashlib.sha256(" ".join(FLAGS).encode()).hexdigest()[:12]))
if not (Path(prefix) / "lib/libavcodec.a").exists():
    print("SKIP the harness: no host FFmpeg at %s (run tests/host/check-wmv-asf.py once, it builds it)" % prefix)
    sys.exit(0)
inc, lib = Path(prefix) / "include", Path(prefix) / "lib"
libs = [str(lib / "libavformat.a"), str(lib / "libavcodec.a"), str(lib / "libswresample.a"), str(lib / "libavutil.a"), "-lm", "-lpthread"]

HARNESS = (Path(__file__).resolve().parent / "check-h264-aac-mft.c").read_text()

with tempfile.TemporaryDirectory() as tmp:
    h = Path(tmp) / "h264_aac_host.c"
    h.write_text(HARNESS)
    exe = Path(tmp) / "h264_aac_host"
    cmd = [os.environ.get("CC", "cc"), "-O1", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
           "-fno-strict-aliasing", "-Wall", "-Wno-int-conversion", "-Wno-implicit-function-declaration", "-Wno-unused-function",
           "-Wno-unused-variable", "-Wno-unused-but-set-variable", "-Wno-pointer-sign", "-Wno-format", "-Wno-missing-braces",
           "-include", str(wine_build / "include/config.h"), "-I" + str(ntdll_unix), "-I" + str(wine / "dlls/winegstreamer"),
           "-I" + str(wine_build / "include"), "-I" + str(wine / "include"), "-I" + str(inc),
           "-D__WINESRC__", "-D_NTSYSTEM_", "-D_ACRTIMP=", "-DWINBASEAPI=", "-DWINE_UNIX_LIB", "-DMADEIRA_WG_HOST_BACKENDS",
           str(h), "-o", str(exe)] + libs
    r = subprocess.run(cmd, capture_output=True, text=True)
    check("the harness compiles with the production file", r.returncode == 0)
    warn = [l for l in r.stderr.splitlines() if "winegstreamer_h264_ios.c" in l and "warning" in l]
    check("no compiler warning in winegstreamer_h264_ios.c", not warn)
    for l in warn[:20]:
        print("   " + l)
    if r.returncode:
        print(r.stderr[-6000:])
    else:
        # LeakSanitizer is Linux's: macOS's ASan runtime refuses detect_leaks=1 and runs nothing
        leaks = sys.platform.startswith("linux")
        env = dict(os.environ, ASAN_OPTIONS="detect_leaks=%d:symbolize=0" % leaks)
        r1 = subprocess.run([str(exe)], env=env, capture_output=True, text=True)
        sys.stdout.write(r1.stdout)
        check("the harness's cases pass (ASan/UBSan clean%s)" % (", no leak" if leaks else ""), r1.returncode == 0)
        logs = [l for l in r1.stderr.splitlines() if l.startswith("[h264]") or l.startswith("[aac]")]
        for needle in ("[h264] created", "[h264] decoder opened on stubvt: profile 77, level 31",
                       "[h264] the stream's pictures are 64x48, the output type 1920x1080: stream change",
                       "[h264] first picture: 64x48", "[h264] stats", "[aac] decoder opened on stubat: 48000Hz 2ch",
                       "[aac] refused: HE-AAC payload type 3"):
            check("the log says '%s'" % needle, any(needle in l for l in logs))
        if r1.returncode:
            print("\n".join(r1.stderr.splitlines()[-40:]))

print("PASS: H.264/AAC transforms" if ok else "FAILED: H.264/AAC transforms")
sys.exit(0 if ok else 1)
