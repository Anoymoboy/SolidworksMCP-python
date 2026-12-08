r"""Probe: ray intersections (add-ray-intersections).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\geometry\probe_rays.py

A 40 x 30 x 20 mm block (x 0..40, y 0..30, z 0..20). Questions: how
RayIntersections takes bodies, points and directions; what each option
flag changes; the layout of GetRayIntersectionsPoints and Topology. Only
documents the probe opened are closed, without saving.
"""

# ruff: noqa: B023

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "assembly"))

from probe_explode import open_titles, p, template, tryp  # noqa: E402

from solidworks_mcp.adapters.base import ExtrusionParameters  # noqa: E402
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks.com_utils import flag  # noqa: E402
from solidworks_mcp.adapters.solidworks.io import _sw_type_info  # noqa: E402

RAYS = [
    ((0.020, 0.015, 0.100), (0, 0, -1)),  # down through z: 20 then 0
    ((-0.010, 0.015, 0.010), (1, 0, 0)),  # along x: 0 then 40
    ((0.100, 0.100, 0.100), (1, 0, 0)),  # misses
    ((0.020, 0.015, 0.010), (0, 1, 0)),  # from inside, toward y=30
]


async def run(a):
    import pythoncom
    import win32com.client as w

    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 40, 30)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    flag(
        a,
        model,
        "GetRayIntersectionsPoints",
        "GetRayIntersectionsTopology",
        "ForceRebuild3",
    )
    part = _sw_type_info.flagged(model, "IPartDoc")
    bodies = list(part.GetBodies2(0, True) or [])
    p("bodies", len(bodies))
    ext = model.Extension
    flag(a, ext, "RayIntersections")
    pts, vecs = [], []
    for o, d in RAYS:
        pts += list(o)
        vecs += list(d)
    vb = w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, bodies)
    vp = w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, pts)
    vv = w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(v) for v in vecs])
    for opts in (0, 1, 2, 3, 4, 7, 8, 15):
        n = tryp(
            f"RayIntersections opts={opts}",
            lambda: ext.RayIntersections(vb, vp, vv, opts, 0.0, 0.0, True),
        )
        raw = a._attempt(lambda: list(model.GetRayIntersectionsPoints()), default="X")
        p(
            f"  opts={opts} n={n} points",
            [round(v, 5) if isinstance(v, float) else v for v in raw]
            if raw != "X"
            else raw,
        )
        topo = a._attempt(
            lambda: list(model.GetRayIntersectionsTopology()), default="X"
        )
        p(
            "  topology",
            None if topo == "X" else [type(t).__name__ for t in topo],
            None
            if topo == "X"
            else [
                a._attempt(
                    lambda t=t: _sw_type_info.flagged(t, "IFace2").GetArea(),
                    default="?",
                )
                for t in topo
            ],
        )
    n = tryp(
        "high precision False",
        lambda: ext.RayIntersections(vb, vp, vv, 15, 0.0, 0.0, False),
    )
    p(
        "  points",
        a._attempt(
            lambda: [round(v, 5) for v in model.GetRayIntersectionsPoints()],
            default="X",
        ),
    )
    n = tryp(
        "hit radius 0.001",
        lambda: ext.RayIntersections(vb, vp, vv, 15, 0.001, 0.0, True),
    )
    p(
        "  points",
        a._attempt(
            lambda: [round(v, 5) for v in model.GetRayIntersectionsPoints()],
            default="X",
        ),
    )
    n = tryp(
        "offset 0.005", lambda: ext.RayIntersections(vb, vp, vv, 15, 0.0, 0.005, True)
    )
    p(
        "  points",
        a._attempt(
            lambda: [round(v, 5) for v in model.GetRayIntersectionsPoints()],
            default="X",
        ),
    )


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    try:
        await run(a)
    finally:
        for title in open_titles(a):
            if title not in before:
                p(
                    "close",
                    title,
                    a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"),
                )
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
