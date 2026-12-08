r"""Probe: face normals for draft and thickness (add-analyze-geometry).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\geometry\probe_draft.py

Part 1: a 40 x 30 mm rectangle extruded 20 mm with 5 degrees draft. Part 2:
a 10 mm radius circle extruded 20 mm with 3 degrees draft (a cone face).
Questions: does IFace2.Normal point outward on planar faces; what
GetTessNorms returns (layout, outward or surface sense); and does a ray
cast from just inside a face along the inward normal hit the far wall
first. Only documents the probe opened are closed, without saving.
"""

# ruff: noqa: B023

from __future__ import annotations

import asyncio
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "assembly"))

from probe_explode import open_titles, p, template  # noqa: E402

from solidworks_mcp.adapters.base import ExtrusionParameters  # noqa: E402
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks.com_utils import flag  # noqa: E402
from solidworks_mcp.adapters.solidworks.io import _sw_type_info  # noqa: E402


def unique(norms, digits=3):
    seen = []
    for i in range(0, len(norms) - 2, 3):
        v = tuple(round(n, digits) + 0.0 for n in norms[i : i + 3])
        if v not in seen:
            seen.append(v)
    return seen


def faces_of(a):
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    part = _sw_type_info.flagged(model, "IPartDoc")
    bodies = list(part.GetBodies2(0, True) or [])
    out = []
    for body in bodies:
        body = _sw_type_info.flagged(body, "IBody2")
        flag(a, body, "GetFaces")
        for face in body.GetFaces() or []:
            face = _sw_type_info.flagged(face, "IFace2")
            flag(
                a,
                face,
                "GetSurface",
                "GetTessNorms",
                "GetTessTriangles",
                "FaceInSurfaceSense",
                "GetArea",
                "GetBox",
                "GetClosestPointOn",
            )
            out.append(face)
    return out


def largest(tris, norms):
    best, area = None, -1.0
    for i in range(0, len(tris) - 8, 9):
        a_, b_, c_ = tris[i : i + 3], tris[i + 3 : i + 6], tris[i + 6 : i + 9]
        u = [b_[k] - a_[k] for k in range(3)]
        v = [c_[k] - a_[k] for k in range(3)]
        cr = [
            u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0],
        ]
        ar = math.sqrt(sum(x * x for x in cr)) / 2
        if ar > area:
            n = [sum(norms[i + 3 * j + k] for j in range(3)) for k in range(3)]
            ln = math.sqrt(sum(x * x for x in n)) or 1
            best = (
                [(a_[k] + b_[k] + c_[k]) / 3 for k in range(3)],
                [x / ln for x in n],
            )
            area = ar
    return best


def describe(a, face):
    surf = _sw_type_info.flagged(face.GetSurface(), "ISurface")
    flag(a, surf, "IsPlane", "IsCylinder", "IsCone")
    kind = (
        "plane"
        if surf.IsPlane()
        else "cylinder"
        if surf.IsCylinder()
        else "cone"
        if surf.IsCone()
        else "other"
    )
    area = round(face.GetArea() * 1e6, 3)
    normal = a._attempt(lambda: [round(v, 4) for v in face.Normal], default="X")
    norms = a._attempt(lambda: list(face.GetTessNorms()), default=[])
    tris = a._attempt(lambda: list(face.GetTessTriangles(True)), default=[])
    p(f"face {kind} area {area} Normal {normal} tess {len(norms)}/{len(tris)}")
    ns = unique(norms)
    pull = (0, 1, 0)
    drafts = sorted(
        round(
            math.degrees(
                math.asin(max(-1, min(1, sum(n[k] * pull[k] for k in range(3)))))
            ),
            3,
        )
        for n in ns
    )
    p("  draft range vs +y", drafts[0], drafts[-1], "samples", len(ns))
    return largest(tris, norms)


async def cast(a, origin_mm, direction):
    res = await a.cast_rays([{"origin_mm": origin_mm, "direction": direction}])
    if not res.is_success:
        p("  cast failed", res.error)
        return
    ray = res.data["rays"][0]
    p(
        "  ray",
        [round(v, 3) for v in origin_mm],
        [round(v, 3) for v in direction],
        "hits",
        [(h["distance_mm"], h["entering"], h["leaving"]) for h in ray["hits"]],
    )


async def run(a):
    for label, draw, faces, neutral in (
        (
            "block",
            lambda: a.add_rectangle(0, 0, 40, 30),
            [[0, 10, -15], [40, 10, -15], [20, 10, 0], [20, 10, -30]],
            [20, 0, -15],
        ),
        ("cylinder", lambda: a.add_circle(0, 0, 10), [[10, 10, 0]], [0, 0, 0]),
    ):
        p(f"===== {label}")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Top")).is_success
        assert (await draw()).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
        res = await a.add_draft(faces, neutral, 5.0)
        p("draft", res.is_success, res.error, res.data)
        for face in faces_of(a):
            got = describe(a, face)
            if got:
                c, n = got
                origin = [c[k] * 1000 - n[k] * 0.001 for k in range(3)]
                await cast(a, origin, [-v for v in n])
        res = await a.close_model(save=False)
        p("close", res.is_success)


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
