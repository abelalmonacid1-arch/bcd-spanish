# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Shared by tests/host/check-fex-*.py: the committed FEX sources each xtajit module is built from.

mk/steps/4130-xtajit64.sh (ARM64EC module) builds the worktree build/src/fex-xtajit64, mk/steps/4160-xtajit-wow64.sh
(WOW64 module) builds build/src/fex-xtajit-wow64; both are pinned in build/pins.txt and carry BCD's FEX changes.

    tree = fex_chain.source(root, "ec")                     # build/src/fex-xtajit64 (checked out by tools/src.sh if missing)
    tree = fex_chain.source(root, "wow")                    # build/src/fex-xtajit-wow64
    copy = fex_chain.copy_sources(tree, tmp)                # Source/, FEXCore/ and External/rpmalloc, to change freely
"""
from pathlib import Path
import shutil, subprocess

WORKTREE = {"ec": "fex-xtajit64", "wow": "fex-xtajit-wow64"}


def source(root, kind):
    """The worktree the module of this kind ("ec" or "wow") is built from."""
    name = WORKTREE[kind]
    wt = Path(root) / "build/src" / name
    if not (wt / "Source").is_dir():
        subprocess.run(["bash", str(Path(root) / "tools/src.sh"), name], check=True, capture_output=True)
    return wt


def copy_sources(fex, dst):
    dst = Path(dst)
    for d in ("Source", "FEXCore"):
        shutil.copytree(Path(fex) / d, dst / d)
    rp = Path(fex) / "External/rpmalloc"
    if rp.is_dir():
        shutil.copytree(rp, dst / "External/rpmalloc")
    return dst
