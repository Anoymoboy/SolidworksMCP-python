"""Live: small 3D arcs between long lines come out as asked.

A robot-arm run reported 3D arcs "much longer than requested" while routing
cables. Not reproduced: this builds an elbow chain of 3 mm arcs among long
lines with the view zoomed out (where sketch snapping is most likely to
grab a nearby point) and checks that every arc SOLIDWORKS made has the
length and end points the three points describe. ``add_3d_arc`` itself
now reads each arc back and undoes one that differs.
"""

from __future__ import annotations

import math

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template

R = 3.0
C = R * (1 - math.cos(math.pi / 4))
S = R * math.sin(math.pi / 4)
CHAIN = [
    ("line", [0, 0, 0], [100, 0, 0]),
    ("arc", [100, 0, 0], [100 + S, 0, C], [100 + R, 0, R]),
    ("line", [100 + R, 0, R], [100 + R, 0, 60]),
    ("arc", [100 + R, 0, 60], [100 + R, C, 60 + S], [100 + R, R, 60 + R]),
    ("line", [100 + R, R, 60 + R], [100 + R, 400, 60 + R]),
    ("arc", [0, 0, 0], [-S, C, 0], [-R, R, 0]),
]


@pytest.mark.asyncio
async def test_small_arcs_in_a_chain(scratch):
    from solidworks_mcp.adapters.solidworks.weldments import _flag

    adapter = scratch.adapter
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_3d_sketch()).is_success
    assert (
        await adapter.add_3d_line([-500, -500, -500], [500, 500, 500])
    ).is_success
    _flag(adapter.currentModel, "ViewZoomtofit2").ViewZoomtofit2()
    replies = []
    for kind, *points in CHAIN:
        made = await (adapter.add_3d_line if kind == "line" else adapter.add_3d_arc)(
            *points
        )
        assert made.is_success, made.error
        if kind == "arc":
            replies.append(made.data)
    evidence("arcs", replies)
    quarter = math.pi * R / 2
    assert [round(r["length_mm"], 3) for r in replies] == [round(quarter, 3)] * 3

    sketch = _flag(adapter.currentSketch, "GetSketchSegments")
    ends = []
    for segment in sketch.GetSketchSegments() or []:
        segment = _flag(segment, "GetType", "GetStartPoint2", "GetEndPoint2")
        if segment.GetType() == 1:
            a, b = segment.GetStartPoint2(), segment.GetEndPoint2()
            ends.append(
                sorted(
                    tuple(round(v * 1000, 3) for v in (p.X, p.Y, p.Z)) for p in (a, b)
                )
            )
    evidence("arc end points read from SOLIDWORKS", ends)
    asked = [
        sorted(tuple(round(v, 3) for v in p) for p in (pts[0], pts[2]))
        for kind, *pts in CHAIN
        if kind == "arc"
    ]
    assert sorted(ends) == sorted(asked)
