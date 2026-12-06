r"""Probe: 3-point arc (add-3-point-arc, task 1.1).

    $env:PYTHONPATH = "src;spikes\sketch_edits"
    .venv\Scripts\python.exe -u spikes\sketch_edits\probe_3point_arc.py

ISketchManager.Create3PointArc(start, end, mid) on the Front Plane: from
(-20, 0) to (20, 0) through (0, 20): a half circle of radius 20, length
62.832 mm. Then collinear points. Read back through the sketch's segments.
"""

from __future__ import annotations

import asyncio

from probe_sketch_edits import manager, p, segments, template, tryp

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle")
        title = model.GetTitle()
        assert (await a.create_sketch("Front")).is_success
        m = manager(a)
        flag(a, m, "Create3PointArc")
        arc = tryp("Create3PointArc(-20,0 / 20,0 / 0,20)", lambda: m.Create3PointArc(-0.02, 0, 0, 0.02, 0, 0, 0, 0.02, 0))
        if arc is not None:
            arc = _sw_type_info.flagged(arc, "ISketchArc")
            flag(a, arc, "GetRadius", "GetCenterPoint2", "GetLength" if False else "GetRadius")
            tryp("  radius", lambda: arc.GetRadius())
            tryp("  centre", lambda: arc.GetCenterPoint2())
        tryp("collinear", lambda: m.Create3PointArc(0, 0.03, 0, 0.02, 0.03, 0, 0.01, 0.03, 0))
        segments(a, "after")
        r = await a.exit_sketch()
        p("exit", r.is_success)
    finally:
        if title:
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
