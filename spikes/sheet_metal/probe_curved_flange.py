"""Probe: an edge flange on a curved edge, and a bend's owning feature (phase 3).

A rolled base flange: a 50 mm line then a 90 degree R30 arc (open profile on
Front), 2 mm thick, 60 mm deep. Pick an arc edge at z = 60, start its profile
with ``InsertSketchForEdgeFlange``, see what the sketch holds, draw a line
profile from where the edge crosses the sketch plane, and build
``InsertSheetMetalEdgeFlange2``. Also: ``IFace2.GetFeature`` of a bend face.

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_curved_flange.py
"""

from __future__ import annotations

import asyncio
import math

from fastmcp import FastMCP
from probe_unfold_fold import box, faces

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker, _null_callout
from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools


async def rolled(a, tools) -> None:
    """A D-shaped plate: 60 x 60 with an R30 round end at x = 60..90."""
    assert (await a.create_part()).is_success
    sketch = await a.create_sketch("Front")
    assert (await a.add_line(0, 0, 60, 0)).is_success
    assert (await a.add_arc(60, 30, 60, 0, 60, 60)).is_success
    assert (await a.add_line(60, 60, 0, 60)).is_success
    assert (await a.add_line(0, 60, 0, 0)).is_success
    assert (await a.exit_sketch()).is_success
    r = await tools["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    print("base flange", r["status"], r.get("message"))


def edges(a):
    model = a.currentModel
    body = sm._flag(model, "GetBodies2").GetBodies2(0, True)[0]
    out = []
    for e in sm._flag(body, "GetEdges").GetEdges():
        e = sm._flag(e, "GetCurve", "GetCurveParams3", "GetStartVertex", "GetEndVertex")
        c = sm._flag(e.GetCurve(), "IsCircle", "IsLine")
        kind = "circle" if c.IsCircle() else ("line" if c.IsLine() else "other")
        sv, ev = e.GetStartVertex(), e.GetEndVertex()
        pts = [[round(v * 1000, 2) for v in sm._flag(x, "GetPoint").GetPoint()] for x in (sv, ev) if x is not None]
        out.append((kind, pts, e, c))
    return out


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    before = {d["title"] for d in (await a.list_open_documents()).data}
    mcp = FastMCP("p")
    await register_sheet_metal_tools(mcp, a, {})
    tools = {t.name: t.fn for t in await mcp.list_tools()}
    try:
        await rolled(a, tools)
        print("box", box(a))
        for k, b, f in faces(a):
            if k == "cyl":
                feat = a._attempt(lambda f=f: sm._flag(f, "GetFeature").GetFeature())
                print("cyl face", b, "feature", feat and (str(feat.Name), a._sm_type(feat)))
        vol = a._sm_volume()
        miter = await tools["add_miter_flange"](
            {"edge_points_mm": [[30, 0, 0], [90, 30, 0], [30, 60, 0]], "profile_mm": [[0, 0, 0], [0, 0, 20]]}
        )
        print("MITER chain", miter["status"], miter.get("message", "")[:160], box(a)[1], "added", round((a._sm_volume() or 0) - (vol or 0), 2))
        model = sm._flag(a.currentModel, "ClearSelection2", "ForceRebuild3", "InsertSketch2", "GetActiveSketch2")
        # Swept flange with a sketch path: convert the arc edge into a sketch on the top face.
        es = edges(a)
        arc = max([x for x in es if x[0] == "circle"], key=lambda x: max(p[2] for p in x[1]))[2]
        from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker as P
        top = [f for k, b, f in faces(a) if k == "plane" and abs(b[2]) < 0.01 and abs(b[5]) < 0.01]
        model.ClearSelection2(True)
        P(a).select(top[0], False, 0)
        model.InsertSketch2(True)
        model.ClearSelection2(True)
        P(a).select(arc, False, 0)
        sm._flag(model.SketchManager, "SketchUseEdge3").SketchUseEdge3(False, False)
        path = model.GetActiveSketch2()
        model.InsertSketch2(True)
        path_feat = a._sm_latest("ProfileFeature")
        plane = a._sm_profile_plane(arc, [0.06, 0, 0])
        profile = a._sm_profile_sketch(plane, [0.06, 0, 0], [0.06, 0, 0.02])
        prof_feat = a._sm_latest("ProfileFeature")
        fm = sm._flag(model.FeatureManager, "CreateDefinition", "CreateFeature")
        for label, pth, prf in (("sketch objs", path, profile), ("features", path_feat, prof_feat)):
            data = fm.CreateDefinition(117)
            try:
                data.Path = pth
                data.Profile = prf
                feat = fm.CreateFeature(data)
            except Exception as exc:  # noqa: BLE001
                feat = f"raised {exc}"
            model.ForceRebuild3(True)
            print("SWEPT", label, getattr(feat, "Name", feat), box(a)[1], "added", round((a._sm_volume() or 0) - (vol or 0), 2))
            if hasattr(feat, "Name"):
                break
    finally:
        for doc in (await a.list_open_documents()).data:
            if doc["title"] not in before:
                a.swApp.CloseDoc(doc["title"])


if __name__ == "__main__":
    asyncio.run(main())
