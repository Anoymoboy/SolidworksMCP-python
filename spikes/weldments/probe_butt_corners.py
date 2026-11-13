"""Probe: CornerTreatmentType 0-3 at creation, on a 500 x 300 rectangle.

    $env:PYTHONPATH = "src"
    .venv/Scripts/python.exe spikes/weldments/probe_butt_corners.py
"""

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import (
    _dispatch_array,
    _flag,
    resolve_profile,
)

RECT = [([0, 0, 0], [500, 0, 0]), ([500, 0, 0], [500, 300, 0]),
        ([500, 300, 0], [0, 300, 0]), ([0, 300, 0], [0, 0, 0])]


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    _root, standards = a._wm_library("ansi inch", "square tube")
    path, config = resolve_profile(standards, "square tube", "2 x 2 x 0.25")
    for corner in (0, 1, 2, 3):
        assert (await a.create_part()).is_success
        await a.create_3d_sketch()
        for s, e in RECT:
            await a.add_3d_line(s, e)
        await a.exit_sketch()
        model = a.currentModel
        segs = a._wm_segments("3DSketch1")
        fm = _flag(model.FeatureManager, "InsertWeldmentFeature",
                   "CreateStructuralMemberGroup", "InsertStructuralWeldment5")
        fm.InsertWeldmentFeature()
        g = fm.CreateStructuralMemberGroup()
        g.Segments = _dispatch_array([segs[n] for n in ("Line1", "Line2", "Line3", "Line4")])
        g.ApplyCornerTreatment = corner != 0
        if corner:
            g.CornerTreatmentType = corner
        f = fm.InsertStructuralWeldment5(path, 1, True, _dispatch_array([g]), config)
        spans = []
        for b in _flag(model, "GetBodies2").GetBodies2(0, True) or ():
            box = [round(v * 1000, 2) for v in _flag(b, "GetBodyBox").GetBodyBox()]
            spans.append(("x", box[0], box[3]) if box[3] - box[0] > 200 else ("y", box[1], box[4]))
        print("type", corner, f is not None, sorted(spans))


if __name__ == "__main__":
    asyncio.run(main())
