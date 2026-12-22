#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""The Direct3D 9 dynamic buffer refresh after a failed rename, run (upstream merge 2026-11-14).

Madeira's dxmt fork imported BCD's rename drain (BCD 63ec5184, their 0a690ad7) and wrote a harness for it,
dxmt/tests/d3d9/check_dynamic_rename_wait.py, which BCD's fork now carries: both refreshWholeMirror callers (vertex and index
buffers) are cut out of d3d9_buffer.cpp and run under ASan/UBSan against a fake device: a rename that fails once or twice, a wait
that succeeds or is abandoned, a direct-mapped buffer, a clean one, a locked one. tests/host/check-d9-rename-wait.py reads the same
code as source invariants; this runs it.

The harness runs on the files of the submodule's commit (git show HEAD:...). The same two functions also carry the
DXMT_D9_IB_RANGE / DXMT_D9_VB_RANGE census and range calls (census::bufferRefresh, m_range.onWholeStored behind
d9ib/d9vb::rangeRefreshEnabled()), which the fake device does not have; those lines are cut out of the copy the harness reads.
SKIP (exit 0) without a dxmt git checkout, the harness or a C++ compiler."""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

R = pathlib.Path(__file__).resolve().parents[2]
D = R / "dxmt"
wf = (R / "build/obj/build-definition.txt").read_text()
if "python3 tests/host/check-dxmt-d9-rename-harness.py" not in wf:
    print("FAIL CI does not run this check")
    sys.exit(1)


def show(path):
    r = subprocess.run(["git", "-C", str(D), "show", f"HEAD:{path}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


harness = show("tests/d3d9/check_dynamic_rename_wait.py") if (D / "src/d3d9").is_dir() else None
buffer_cpp = show("src/d3d9/d3d9_buffer.cpp") if harness else None
if not harness or not buffer_cpp:
    # A pin of the 2026-11-14 merge or later must carry the harness (its marker: the fork's in-process share switch); only an
    # older pin, or no checkout at all, is a SKIP.
    marker = show("src/d3d11/d3d11_texture_device.cpp") if (D / "src/d3d9").is_dir() else None
    if marker and b"MADEIRA_D3D11_LOCAL_SHARE" in marker:
        print("FAIL the dxmt pin is of the 2026-11-14 merge or later but tests/d3d9/check_dynamic_rename_wait.py is not in it")
        print("FAILED: dxmt-d9-rename-harness")
        sys.exit(1)
    print("SKIP: no dxmt git checkout with tests/d3d9/check_dynamic_rename_wait.py (a pin older than the 2026-11-14 merge)")
    sys.exit(0)
if not shutil.which("c++"):
    print("SKIP: no c++ compiler")
    sys.exit(0)
with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    (t / "tests/d3d9").mkdir(parents=True)
    (t / "src/d3d9").mkdir(parents=True)
    (t / "tests/d3d9/check_dynamic_rename_wait.py").write_bytes(harness)
    # the range refreshes' census and range calls, which the harness's fake device does not have
    text = buffer_cpp.decode()
    text, n_census = re.subn(r"\n *census::bufferRefresh\(census::kRefresh(?:Vb|Ib)Whole, m_size\);", "", text)
    text, n_range = re.subn(r"\n *if \(d9(?:ib|vb)::rangeRefreshEnabled\(\)\)\n *m_range\.onWholeStored\(m_writeLocked, m_size\);", "", text)
    if n_census != 2 or n_range != 2:
        print(f"FAIL expected the census and range calls in both refreshWholeMirror (census {n_census}, range {n_range})")
        print("FAILED: dxmt-d9-rename-harness")
        sys.exit(1)
    (t / "src/d3d9/d3d9_buffer.cpp").write_text(text)
    r = subprocess.run([sys.executable, str(t / "tests/d3d9/check_dynamic_rename_wait.py")], capture_output=True, text=True)
    print((r.stdout + r.stderr).strip()[-3000:])
    if r.returncode != 0 or "PASS" not in r.stdout:
        print("FAILED: dxmt-d9-rename-harness")
        sys.exit(1)
print("PASS: both Direct3D 9 mirror refreshes retry after the GPU drain (the pinned source, run under ASan/UBSan)")
