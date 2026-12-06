r"""Probe: intersection curves into the open sketch (add-intersection-curve, task 1.1).

    $env:PYTHONPATH = "src;spikes\sketch_edits"
    .venv\Scripts\python.exe -u spikes\sketch_edits\probe_intersection.py

A 60 x 40 x 10 mm plate centred on the origin (x -30..30, y -20..20, z
0..10). A sketch on the Right Plane (x = 0) cuts it: the four faces the
plane crosses are selected with SelectByID2 and IModelDoc2.
Sketch3DIntersections is called; the sketch's segments are read back
(hand: 40, 40, 10, 10 mm). Then the same with only the top face. Only the
probe's own part is closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio

from probe_sketch_edits import p, segments, template, tryp

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


def null():
    import pythoncom
    import win32com.client as w

    return w.VARIANT(pythoncom.VT_DISPATCH, None)


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle", "Sketch3DIntersections", "ClearSelection2")
        title = model.GetTitle()
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(-30, -20, 30, 20)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        for label, points in (
            ("four faces", [(0, 0, 10), (0, 0, 0), (0, 20, 5), (0, -20, 5)]),
            ("top face only", [(0, 0, 10)]),
        ):
            from solidworks_mcp.adapters.solidworks.part_features import resolve_faces

            faces = resolve_faces(a, [list(map(float, pt)) for pt in points])
            p("faces found", len(faces))
            assert (await a.create_sketch("Right")).is_success
            model.ClearSelection2(True)
            for i, face in enumerate(faces):
                ent = _sw_type_info.flagged(face, "IEntity")
                flag(a, ent, "Select4")
                tryp(f"Select4 face {i}", lambda ent=ent, i=i: ent.Select4(i > 0, null()))
            tryp(f"[{label}] Sketch3DIntersections", lambda: model.Sketch3DIntersections())
            model.ClearSelection2(True)
            segments(a, label)
            r = await a.exit_sketch()
            p("exit", r.is_success, r.error)
    finally:
        if title:
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
