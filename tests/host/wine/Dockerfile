# SPDX-License-Identifier: GPL-3.0-or-later
# Wine for arm64 Linux with FEX (Hangover): runs x86-64 programs with ARM64EC DLLs, for the checks that load BCD's DLLs.
# debian:trixie-slim, linux/arm64
FROM debian@sha256:ce37a7687975666b0c8a9df65d81d466f03c8bc7296f4e1d36ecc5e4a592e0e7
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
 && mkdir /hangover && cd /hangover \
 && curl -fsSL --retry 3 -o h.tar https://github.com/AndreRH/hangover/releases/download/hangover-12.0-rc3/hangover_12.0-rc3_debian13_trixie_arm64.tar \
 && echo "0dd5089160a469ed511f8ba9fa73399126247be03638429df5d4009ffae14940  h.tar" | sha256sum -c - \
 && tar -xf h.tar && apt-get install -y --no-install-recommends ./hangover-*.deb \
 && rm -rf /hangover /var/lib/apt/lists/*
