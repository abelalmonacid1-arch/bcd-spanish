#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The VC++ runtime DLLs from Microsoft (app/Madeira/x86_64-vcruntime).
# inputs: build/vcruntime
bash build/vcruntime/fetch.sh
n=$(ls app/Madeira/x86_64-vcruntime/*.dll 2>/dev/null | wc -l | tr -d ' ')
[ "$n" -ge 14 ] || echo "::warning::$n of the 14 VC++ runtime DLLs: games built with MSVC will not start (tools/fetch-vcruntime.md)"
