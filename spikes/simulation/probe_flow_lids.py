r"""Probe: close an opening with a lid (sketch on the end face, convert its hole, extrude).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_flow_lids.py <folder>

An open tube revolved about y: bore r = 5 mm, wall to r = 15 mm, y = 0 to
200 mm. On the annular end face at y = 0 (point (10, 0, 0) mm): its loops
(``IFace2.GetLoops``, ``ILoop2.IsOuter``), the face selected
(``IEntity.Select4``), ``ISketchManager.InsertSketch(True)`` opens a sketch
on it, the inner loop's edges selected and ``SketchUseEdge3(False, False)``
copies them, the sketch closed, and a 3 mm blind extrusion. Hand: the body
grows by pi 5^2 3 = 235.6 mm^3 and its box reaches y = -3 mm (outward), not
into the bore.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters, RevolveParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info
from solidworks_mcp.adapters.solidworks.part_features import resolve_faces
from solidworks_mcp.adapters.solidworks.sketch_edits import _null


def p(*a):
    print(*a, flush=True)


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001
        p(label, "raised", repr(exc)[:300])
        return None


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


def body_state(a):
    model = _sw_type_info.flagged(a.currentModel, "IPartDoc")
    flag(a, model, "GetBodies2")
    bodies = a._attempt(lambda: model.GetBodies2(0, False)) or ()
    out = []
    for raw in bodies:
        body = _sw_type_info.flagged(raw, "IBody2")
        flag(a, body, "GetBodyBox", "GetMassProperties")
        box = [round(v * 1000, 3) for v in body.GetBodyBox()]
        mass = body.GetMassProperties(1.0)
        out.append((box, round(mass[3] * 1e9, 3)))
    return out


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle", "ClearSelection2", "InsertSketch", "FirstFeature")
        title = model.GetTitle()
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_centerline(0, -20, 0, 220)).is_success
        pts = [(5, 0), (15, 0), (15, 200), (5, 200)]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
            assert (await a.add_line(x1, y1, x2, y2)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_revolve(RevolveParameters(angle=360))).is_success
        p("before", body_state(a))

        face = _sw_type_info.flagged(resolve_faces(a, [[10, 0, 0]])[0], "IFace2")
        flag(a, face, "GetLoops", "Normal", "IGetSurface")
        p("normal", tryp("Normal", lambda: face.Normal()))
        loops = face.GetLoops() or ()
        p("loops", len(loops))
        inner = []
        for loop in loops:
            loop = _sw_type_info.flagged(loop, "ILoop2")
            flag(a, loop, "IsOuter", "GetEdges")
            outer = loop.IsOuter()
            edges = loop.GetEdges() or ()
            p("  loop outer", outer, "edges", len(edges))
            if outer:
                inner.extend(edges)

        model.ClearSelection2(True)
        ent = _sw_type_info.flagged(face, "IEntity")
        flag(a, ent, "Select4")
        p("select face", ent.Select4(False, _null()))
        manager = model.SketchManager
        flag(a, manager, "SketchUseEdge3", "InsertSketch")
        manager.InsertSketch(True)
        p("active sketch", manager.ActiveSketch is not None)
        model.ClearSelection2(True)
        for i, edge in enumerate(inner):
            e = _sw_type_info.flagged(edge, "IEntity")
            flag(a, e, "Select4")
            p("select edge", e.Select4(i > 0, _null()))
        p("SketchUseEdge3", tryp("use", lambda: manager.SketchUseEdge3(False, False)))
        model.ClearSelection2(True)
        manager.InsertSketch(True)
        r = await a.create_extrusion(ExtrusionParameters(depth=3))
        p("extrude", r.is_success, r.error, r.data)
        p("after", body_state(a))
        feats = []
        f = model.FirstFeature()
        while f is not None and len(feats) < 40:
            feats.append(f.Name)
            f = f.GetNextFeature()
        p("features", feats)
    finally:
        if title and not os.environ.get("KEEP"):
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
