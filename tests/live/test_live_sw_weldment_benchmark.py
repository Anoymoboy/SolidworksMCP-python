"""Real-SolidWorks checks: the weldment sample benchmark (Q1-Q5) built only with tools.

The benchmark's answers, all accepted on 2026-11-13, are the expected values:
- Q1: 18101 g;
- Q2: 13925 mm;
- Q3: 77001.07 g;
- Q4: 94379 g;
- Q5: 4602.12 g.

SOLIDWORKS measures the WLDM-EX1 section 0.002 % under its hand area, so
the masses are checked against what it reports (design.md D4 of
``openspec/changes/archive/2026-11-13-weldment-benchmark-gaps``).

The frame (Q2): a 1700 × 1000 mm base on the XZ plane (origin at its
front-left corner, extending to z = -1000) with an R500 semicircle at
x = 1700. The top outline at y = 700 is pulled in by 700 tan 10° = 123.43 mm
on the left and the sides. Four legs join the corners.

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
import os
import shutil
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_weldments import _expand_cut_list, _show, _tools

D = 700 * math.tan(math.radians(10))
R_TOP = 500 - D
# A new standard per run: the parts that use the profile keep its file locked
# until the scratch fixture closes them, after the test, so the next run
# clears the old ones instead.
_BENCHMARK_PREFIX = "mcp-live-benchmark"
_BENCHMARK = {
    "standard": f"{_BENCHMARK_PREFIX}-{os.getpid()}",
    "profile_type": "benchmark",
    "size": "WLDM-EX1",
}

_LEGS = {
    "fl": ([0, 0, 0], [D, 700, -D]),
    "bl": ([0, 0, -1000], [D, 700, -1000 + D]),
    "fr": ([1700, 0, 0], [1700, 700, -D]),
    "br": ([1700, 0, -1000], [1700, 700, -1000 + D]),
}
# A point on the top face of the bottom-left rail, and on the bottom face of
# the top-left rail (the rails stand 90 mm tall, 60 mm wide).
_FLOOR_FACE = [0, 45, -500]
_ROOF_FACE = [D, 655, -500]


def _clean_benchmark_standard(adapter: Any) -> None:
    """Remove this and earlier runs' benchmark standards (best effort: a locked one stays)."""
    root = adapter._wm_library_root()
    for name in os.listdir(root):
        if name.startswith(_BENCHMARK_PREFIX):
            shutil.rmtree(os.path.join(root, name), ignore_errors=True)


def _leg_face_point(key: str, along: float = 350.0) -> list[float]:
    """A point on the leg's face 45 mm out along the profile's vertical axis.

    The legs' vertical (90 mm) axis is aligned with the base line along x, so
    that axis is x projected square to the leg.
    """
    start, end = _LEGS[key]
    t = [end[i] - start[i] for i in range(3)]
    length = math.hypot(*t)
    t = [v / length for v in t]
    v = [1.0 - t[0] * t[0], -t[0] * t[1], -t[0] * t[2]]
    norm = math.hypot(*v)
    v = [c / norm for c in v]
    return [start[i] + along * t[i] + 45.0 * v[i] for i in range(3)]


async def _save_benchmark_profile(
    adapter: Any, tools: dict[str, Any]
) -> dict[str, Any]:
    """Q1's profile: 60 × 90 with R5 outer corners and a 10 mm wall."""
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert sketch.is_success, sketch.error
    x, y, r = 30.0, 45.0, 5.0
    for kind, *args in (
        ("line", -x + r, -y, x - r, -y),
        ("arc", x - r, -y + r, x - r, -y, x, -y + r),
        ("line", x, -y + r, x, y - r),
        ("arc", x - r, y - r, x, y - r, x - r, y),
        ("line", x - r, y, -x + r, y),
        ("arc", -x + r, y - r, -x + r, y, -x, y - r),
        ("line", -x, y - r, -x, -y + r),
        ("arc", -x + r, -y + r, -x, -y + r, -x + r, -y),
    ):
        drawn = await (
            adapter.add_line(*args) if kind == "line" else adapter.add_arc(*args)
        )
        assert drawn.is_success, drawn.error
    assert (await adapter.add_rectangle(-20, -35, 20, 35)).is_success
    assert (await adapter.exit_sketch()).is_success
    saved = await tools["create_weldment_profile"](
        {"sketch_name": sketch.data, **_BENCHMARK, "overwrite": True}
    )
    assert saved["status"] == "success", saved
    return saved


async def _grams(adapter: Any) -> float:
    mass = await adapter.get_mass_properties()
    assert mass.is_success, mass.error
    return float(mass.data.mass) * 1000.0


@pytest.mark.asyncio
@pytest.mark.timeout(
    1200
)  # five benchmark questions, paced, run past the 300 s default
async def test_weldment_sample_benchmark(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    _clean_benchmark_standard(adapter)
    try:
        # Q1: the profile, then a mitred 500 x 800 frame (A.sldprt's sketch).
        await _save_benchmark_profile(adapter, tools)
        assert (await adapter.create_part()).is_success
        assert (await tools["create_3d_sketch"]({}))["status"] == "success"
        names = []
        for start, end in (
            ([0, 0, 0], [500, 0, 0]),
            ([500, 0, 0], [500, 0, -800]),
            ([500, 0, -800], [0, 0, -800]),
            ([0, 0, -800], [0, 0, 0]),
        ):
            line = await tools["add_3d_line"]({"start_mm": start, "end_mm": end})
            names.append(line["data"]["segment_name"])
        assert (await adapter.exit_sketch()).is_success
        frame = await tools["add_structural_member"](
            {"sketch_name": "3DSketch1", **_BENCHMARK, "groups": [{"segments": names}]}
        )
        assert frame["status"] == "success", frame
        assert (await adapter.set_material("1060 Alloy")).is_success
        _show(adapter)
        q1 = await _grams(adapter)
        evidence("Q1 mass of the mitred frame (g), answer c) 18101", round(q1, 2))
        assert q1 == pytest.approx(18101.41, abs=0.05)

        # Q2: the 3D sketch with both semicircles.
        assert (await adapter.create_part()).is_success
        assert (await tools["create_3d_sketch"]({}))["status"] == "success"

        async def line(start: list[float], end: list[float]) -> str:
            made = await tools["add_3d_line"]({"start_mm": start, "end_mm": end})
            assert made["status"] == "success", made
            return made["data"]["segment_name"]

        async def arc(
            start: list[float], through: list[float], end: list[float]
        ) -> str:
            made = await tools["add_3d_arc"](
                {"start_mm": start, "through_mm": through, "end_mm": end}
            )
            assert made["status"] == "success", made
            return made["data"]["segment_name"]

        bottom = [
            await line([0, 0, 0], [1700, 0, 0]),
            await arc([1700, 0, 0], [2200, 0, -500], [1700, 0, -1000]),
            await line([1700, 0, -1000], [0, 0, -1000]),
            await line([0, 0, -1000], [0, 0, 0]),
        ]
        top = [
            await line([D, 700, -D], [1700, 700, -D]),
            await arc(
                [1700, 700, -D], [1700 + R_TOP, 700, -500], [1700, 700, -1000 + D]
            ),
            await line([1700, 700, -1000 + D], [D, 700, -1000 + D]),
            await line([D, 700, -1000 + D], [D, 700, -D]),
        ]
        legs = {key: await line(*ends) for key, ends in _LEGS.items()}
        assert (await adapter.exit_sketch()).is_success
        lengths = await tools["get_sketch_lengths"]({"sketch_name": "3DSketch1"})
        _show(adapter)
        evidence(
            "Q2 total 3D sketch length (mm), answer 13925",
            {
                "total": lengths["data"]["total_length_mm"],
                "arcs": [
                    s["length_mm"]
                    for s in lengths["data"]["segments"]
                    if s["type"] == "arc"
                ],
            },
        )
        assert lengths["data"]["segment_count"] == 12
        assert lengths["data"]["total_length_mm"] == pytest.approx(13924.58, abs=0.01)

        # Q3: End Butt1 rails along both outlines.
        rails = await tools["add_structural_member"](
            {
                "sketch_name": "3DSketch1",
                **_BENCHMARK,
                "groups": [
                    {"segments": bottom, "corner_treatment": "butt1"},
                    {"segments": top, "corner_treatment": "butt1"},
                ],
            }
        )
        assert rails["status"] == "success", rails
        assert (await adapter.set_material("1060 Alloy")).is_success
        _show(adapter)
        q3 = await _grams(adapter)
        evidence("Q3 mass of the butt-jointed rails (g), answer 77001.07", round(q3, 2))
        assert q3 == pytest.approx(77001.15, abs=0.05)

        # Q4: legs, vertical profile axis along segment #1, trimmed to the rails.
        legs_member = await tools["add_structural_member"](
            {
                "sketch_name": "3DSketch1",
                **_BENCHMARK,
                "groups": [
                    {
                        "segments": [legs[key]],
                        "corner_treatment": "none",
                        "align_with_segment": bottom[0],
                        "align_axis": "vertical",
                    }
                    for key in _LEGS
                ],
            }
        )
        assert legs_member["status"] == "success", legs_member
        read = await tools["get_structural_member"](
            {"feature_name": legs_member["data"]["feature"]}
        )
        assert read["data"]["groups"][0]["align_with_segment"] == bottom[0]
        assert read["data"]["groups"][0]["align_axis"] == "vertical"
        leg_points = [_leg_face_point(key) for key in _LEGS]
        floor = await tools["trim_members_to_plane"](
            {"member_points_mm": leg_points, "face_point_mm": _FLOOR_FACE}
        )
        assert floor["status"] == "success", floor
        roof = await tools["trim_members_to_plane"](
            {"member_points_mm": leg_points, "face_point_mm": _ROOF_FACE}
        )
        assert roof["status"] == "success", roof
        _show(adapter)
        q4 = await _grams(adapter)
        evidence(
            "Q4 mass with the four trimmed legs (g), answer b) 94379", round(q4, 2)
        )
        assert q4 == pytest.approx(94379.41, abs=0.05)

        # Q5: the front-left leg and both top rails in one mitred corner.
        removed = await adapter.delete_feature(roof["data"]["feature"])
        assert removed.is_success, removed.error
        again = await tools["trim_members_to_plane"](
            {"member_points_mm": leg_points[1:], "face_point_mm": _ROOF_FACE}
        )
        assert again["status"] == "success", again
        corner = await tools["miter_corner"](
            {"sketch_name": "3DSketch1", "segments": [legs["fl"], top[0], top[3]]}
        )
        assert corner["status"] == "success", corner
        leg = await tools["get_body_mass_properties"](
            {"body_points_mm": [_leg_face_point("fl")]}
        )
        _show(adapter)
        _expand_cut_list(adapter)
        evidence(
            "Q5 mass of the mitred front-left leg (g), answer 4602.12",
            leg["data"]["bodies"][0]["mass_g"],
        )
        assert leg["data"]["bodies"][0]["mass_g"] == pytest.approx(4602.03, abs=0.05)
        everything = await tools["get_body_mass_properties"]({})
        assert len(everything["data"]["bodies"]) == 12
        assert everything["data"]["total"]["mass_g"] == pytest.approx(
            await _grams(adapter), abs=0.01
        )
    finally:
        _clean_benchmark_standard(adapter)


@pytest.mark.asyncio
async def test_butt1_runs_one_member_through_each_corner(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    assert (await tools["create_3d_sketch"]({}))["status"] == "success"
    names = []
    for start, end in (
        ([0, 0, 0], [500, 0, 0]),
        ([500, 0, 0], [500, 300, 0]),
        ([500, 300, 0], [0, 300, 0]),
        ([0, 300, 0], [0, 0, 0]),
    ):
        made = await tools["add_3d_line"]({"start_mm": start, "end_mm": end})
        names.append(made["data"]["segment_name"])
    assert (await adapter.exit_sketch()).is_success
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            "standard": "ansi inch",
            "profile_type": "square tube",
            "size": "2 x 2 x 0.25",
            "groups": [{"segments": names, "corner_treatment": "butt1"}],
        }
    )
    assert member["status"] == "success", member
    _show(adapter)
    bodies = await tools["get_body_mass_properties"]({})
    centres = sorted(
        round(b["center_of_mass_mm"][0], 2)
        for b in bodies["data"]["bodies"]
        if abs(b["center_of_mass_mm"][1] - 150) > 100
    )
    evidence("butt1: x of the two 500 mm members' centres (mm)", centres)
    # One runs -25.4..474.6, the other 25.4..525.4; with no treatment or a
    # miter both would be centred at 250.
    assert centres == [pytest.approx(224.6, abs=0.01), pytest.approx(275.4, abs=0.01)]
    read = await tools["get_structural_member"](
        {"feature_name": member["data"]["feature"]}
    )
    assert read["data"]["groups"][0]["corner_treatment"] == "butt1"


@pytest.mark.asyncio
async def test_plane_trim_by_point_and_normal_and_refusals(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    assert (await tools["create_3d_sketch"]({}))["status"] == "success"
    post = await tools["add_3d_line"]({"start_mm": [0, 0, 0], "end_mm": [0, 400, 0]})
    bad_arc = await tools["add_3d_arc"](
        {"start_mm": [0, 0, 0], "through_mm": [1, 1, 1], "end_mm": [2, 2, 2]}
    )
    assert (await adapter.exit_sketch()).is_success
    evidence("add_3d_arc through three points on one line", bad_arc)
    assert bad_arc["error_type"] == "invalid_input"
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            "standard": "ansi inch",
            "profile_type": "square tube",
            "size": "2 x 2 x 0.25",
            "groups": [{"segments": [post["data"]["segment_name"]]}],
        }
    )
    assert member["status"] == "success", member
    before = member["data"]["volume_mm3"]
    cut = await tools["trim_members_to_plane"](
        {
            "member_points_mm": [[25.4, 200, 0]],
            "point_mm": [0, 300, 0],
            "normal": [0, -1, 0],
        }
    )
    _show(adapter)
    evidence("trim_members_to_plane at y = 300, keeping below", cut["data"])
    assert cut["status"] == "success", cut
    # A quarter of the 400 mm post is gone.
    assert cut["data"]["volume_mm3"] == pytest.approx(before * 0.75, rel=1e-6)

    missed = await tools["trim_members_to_plane"](
        {
            "member_points_mm": [[25.4, 200, 0]],
            "point_mm": [0, 500, 0],
            "normal": [0, 1, 0],
        }
    )
    end_trim = await tools["trim_extend_members"](
        {
            "corner_type": "end_trim",
            "trim_points_mm": [[25.4, 200, 0]],
            "boundary_points_mm": [[25.4, 100, 0]],
        }
    )
    lonely = await tools["miter_corner"](
        {
            "sketch_name": "3DSketch1",
            "segments": [post["data"]["segment_name"], "Line9"],
        }
    )
    evidence(
        "a plane that misses, end_trim, an unknown segment", [missed, end_trim, lonely]
    )
    assert missed["error_type"] == "invalid_input"
    assert end_trim["error_type"] == "invalid_input"
    assert "trim_members_to_plane" in end_trim["message"]
    assert lonely["error_type"] == "invalid_input"
