#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Check DXMT's guard against encoding ordinary Direct3D 11 draws whose graphics pipeline failed.

Reads the committed source in the dxmt submodule (DXMT_SRC_DIR overrides it): the encoder's
ordinary_pso_failed flag, its use in the six ordinary draws before anything is encoded, and the
pipeline binding that sets it and logs [graphics-pso-skip]."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path("src/d3d11/d3d11_context_impl.cpp")
HEADER = Path("src/dxmt/dxmt_context.hpp")
MARKER = "[graphics-pso-skip] "
DRAWS = (
    "Draw", "DrawIndexed", "DrawInstanced", "DrawIndexedInstanced",
    "DrawIndexedInstancedIndirect", "DrawInstancedIndirect",
)


def function(source, name):
    start = source.index(f"\n  {name}(")
    return source[start:source.index("\n  }\n", start)]


def main():
    tree = Path(os.environ.get("DXMT_SRC_DIR", ROOT / "dxmt"))
    if not (tree / SOURCE).is_file():
        print(f"SKIP source checks: no DXMT source at {tree}")
        return
    source = (tree / SOURCE).read_text()
    header = (tree / HEADER).read_text()
    assert "bool ordinary_pso_failed = false;" in header
    for name in DRAWS:
        draw = function(source, name)
        guard = draw.index("if (enc.ordinary_pso_failed)")
        assert guard < draw.index("enc.bumpVisibilityResultOffset()"), name
        assert guard < draw.index("enc.encodeRenderCommand"), name
        if name.endswith("Indirect"):
            assert guard < draw.index("enc.access<true>"), name
    selected = function(source, "FinalizeCurrentRenderPipeline")
    assert selected.index("GetPipeline(&GraphicsPipeline)") < selected.index(
        "enc.ordinary_pso_failed = !GraphicsPipeline.PipelineState;"
    ) < selected.index("if (enc.ordinary_pso_failed)") < selected.index("WMTRenderCommandSetPSO")
    assert MARKER in selected and "(count & 0x3ff) == 0" in selected
    for name in ("Dispatch", "DispatchIndirect", "DrawAuto", "FinalizeGeometryRenderPipeline",
                 "FinalizeTessellationRenderPipeline"):
        assert "ordinary_pso_failed" not in function(source, name), name
    print("PASS: six DXMT ordinary draws guarded, bind order, unrelated paths untouched")


if __name__ == "__main__":
    main()
