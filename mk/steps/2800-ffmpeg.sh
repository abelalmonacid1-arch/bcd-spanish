#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# FFmpeg for iOS (app/Madeira/libav*.a, libswresample.a).
# inputs: build/ffmpeg cmd:xcodebuild%20-version cmd:xcrun%20--sdk%20iphoneos%20--show-sdk-version
# outputs: app/Madeira/libavformat.a app/Madeira/libavcodec.a app/Madeira/libswresample.a app/Madeira/libavutil.a
bash build/ffmpeg/build.sh
ls -la app/Madeira/libav*.a app/Madeira/libswresample.a
