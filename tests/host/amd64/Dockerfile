# SPDX-License-Identifier: GPL-3.0-or-later
# x86-64 Linux with a C compiler and Python, for the checks that run x86-64 code.
# debian:trixie-slim, linux/amd64
FROM debian@sha256:110eb7328fd5fe79e6ffe98b9049db1d444f645f6978f5b3575aefdf998d4dea
RUN apt-get update && apt-get install -y --no-install-recommends clang lld libc6-dev python3 && rm -rf /var/lib/apt/lists/*
