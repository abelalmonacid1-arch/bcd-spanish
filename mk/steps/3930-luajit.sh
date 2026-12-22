#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# The GC64 LuaJIT for LOVE games (app/Madeira/compat).
# inputs: pin:luajit-stock pin:luajit-comments build/luajit-x64/build.sh
# outputs: app/Madeira/compat/love/lua51.dll app/Madeira/compat/lua-c-comments/lua51.dll
bash build/luajit-x64/build.sh
