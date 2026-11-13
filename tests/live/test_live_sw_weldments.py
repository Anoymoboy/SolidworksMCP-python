"""Real-SolidWorks checks for weldments: 3D sketch, profiles, structural members.

The frame is a 500 x 300 mm rectangle at z = 0 plus a 400 mm leg up from the
origin, in ANSI inch square tube 2 x 2 x 0.25 (50.8 mm square). Lengths are
the cut list's LENGTH. A mitred member's LENGTH is its outer length: the sketch
length plus one tube width (500 + 50.8). The leg is trimmed against the
frame's top face (400 - 25.4). Measured on SW 2025, 2026-11-13.

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence

_PROFILE = {
    "standard": "ansi inch",
    "profile_type": "square tube",
    "size": "2 x 2 x 0.25",
}
_RECTANGLE = [
    ([0, 0, 0], [500, 0, 0]),
    ([500, 0, 0], [500, 300, 0]),
    ([500, 300, 0], [0, 300, 0]),
    ([0, 300, 0], [0, 0, 0]),
]
_LEG = ([0, 0, 0], [0, 0, 400])


async def _tools(adapter: Any) -> dict[str, Any]:
    """Register the weldment tools against ``adapter``; name -> fn."""
    from fastmcp import FastMCP

    from solidworks_mcp.tools.weldments import register_weldment_tools

    mcp = FastMCP("weldments-live")
    await register_weldment_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _sketch(adapter: Any, tools: dict[str, Any], lines: list) -> list[str]:
    """A new part with a closed 3D sketch of ``lines``; the segment names."""
    assert (await adapter.create_part()).is_success
    opened = await tools["create_3d_sketch"]({})
    assert opened["status"] == "success", opened
    names = []
    for start, end in lines:
        line = await tools["add_3d_line"]({"start_mm": start, "end_mm": end})
        assert line["status"] == "success", line
        names.append(line["data"]["segment_name"])
    assert (await adapter.exit_sketch()).is_success
    return names


def _lengths(data: dict[str, Any]) -> list[tuple[int, float]]:
    return sorted((m["quantity"], m["length_mm"]) for m in data["members"])


def _body_extents(adapter: Any) -> list[tuple[float, ...]]:
    """Each body's box size (dx, dy, dz) in mm, sorted."""
    from solidworks_mcp.adapters.solidworks.weldments import _flag

    def _read() -> list[tuple[float, ...]]:
        bodies = _flag(adapter.currentModel, "GetBodies2").GetBodies2(0, True) or ()
        out = []
        for body in bodies:
            box = _flag(body, "GetBodyBox").GetBodyBox()
            out.append(tuple(round((box[i + 3] - box[i]) * 1000, 2) for i in range(3)))
        return sorted(out)

    result = adapter._handle_com_operation("read_body_boxes", _read)
    assert result.is_success, result.error
    return result.data


@pytest.mark.asyncio
async def test_3d_sketch_lines_are_named_and_exit_sketch_closes_it(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    names = await _sketch(adapter, tools, [*_RECTANGLE, _LEG])
    evidence("3D sketch segment names", names)
    assert names == ["Line1", "Line2", "Line3", "Line4", "Line5"]
    missing = await tools["add_3d_line"]({"start_mm": [0, 0, 0], "end_mm": [1, 0, 0]})
    assert missing["status"] == "error"
    assert "create_3d_sketch" in missing["message"]


@pytest.mark.asyncio
async def test_list_weldment_profiles_reads_sizes(scratch):
    tools = await _tools(scratch.adapter)
    listed = await tools["list_weldment_profiles"](
        {"standard": "ANSI Inch", "profile_type": "square tube"}
    )
    evidence("list_weldment_profiles ansi inch / square tube", listed)
    assert listed["status"] == "success", listed
    sizes = listed["data"]["standards"][0]["types"][0]["sizes"]
    assert "2 x 2 x 0.25" in sizes

    unknown = await tools["list_weldment_profiles"]({"standard": "zz unknown std"})
    assert unknown["status"] == "error"
    assert unknown["error_type"] == "invalid_input"
    assert "ansi inch" in unknown["message"]


@pytest.mark.asyncio
async def test_mitred_frame_with_a_leg(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    names = await _sketch(adapter, tools, [*_RECTANGLE, _LEG])
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            **_PROFILE,
            "groups": [{"segments": names[:4]}, {"segments": [names[4]]}],
        }
    )
    evidence("add_structural_member mitred frame + leg", member)
    assert member["status"] == "success", member
    evidence("member lengths, mitred (quantity, mm)", _lengths(member["data"]))
    data = member["data"]
    assert data["weldment_added"] is True
    assert data["body_count"] == 5
    assert _lengths(data) == [
        (1, pytest.approx(374.6, abs=0.05)),
        (2, pytest.approx(350.8, abs=0.05)),
        (2, pytest.approx(550.8, abs=0.05)),
    ]


@pytest.mark.asyncio
async def test_gaps_shorten_the_members(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    names = await _sketch(adapter, tools, [*_RECTANGLE, _LEG])
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            **_PROFILE,
            "groups": [
                {"segments": names[:4], "gap_within_group_mm": 5},
                {"segments": [names[4]], "gap_other_groups_mm": 10},
            ],
        }
    )
    evidence("add_structural_member with gaps", member)
    assert member["status"] == "success", member
    evidence("member lengths, 5 mm miter gap + 10 mm leg gap", _lengths(member["data"]))
    # A 5 mm miter gap shortens the outer length by 5 * sqrt(2).
    assert _lengths(member["data"]) == [
        (1, pytest.approx(364.6, abs=0.05)),
        (2, pytest.approx(343.73, abs=0.05)),
        (2, pytest.approx(543.73, abs=0.05)),
    ]


@pytest.mark.asyncio
async def test_no_corner_treatment_keeps_sketch_lengths(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    names = await _sketch(adapter, tools, _RECTANGLE)
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            **_PROFILE,
            "groups": [{"segments": names, "corner_treatment": "none"}],
        }
    )
    evidence("add_structural_member corner_treatment none", member)
    assert member["status"] == "success", member
    evidence("member lengths, no corner treatment", _lengths(member["data"]))
    assert _lengths(member["data"]) == [
        (2, pytest.approx(300.0, abs=0.05)),
        (2, pytest.approx(500.0, abs=0.05)),
    ]


@pytest.mark.asyncio
async def test_a_branching_group_builds_nothing(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    names = await _sketch(adapter, tools, [*_RECTANGLE, _LEG])
    member = await tools["add_structural_member"](
        {"sketch_name": "3DSketch1", **_PROFILE, "groups": [{"segments": names}]}
    )
    evidence("add_structural_member branching group", member)
    assert member["status"] == "error"
    assert member["error_type"] == "invalid_input"
    assert "branches" in member["message"]
    assert _body_extents(adapter) == []


@pytest.mark.asyncio
async def test_unknown_size_and_segment_are_invalid_input(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    names = await _sketch(adapter, tools, _RECTANGLE)
    size = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            **{**_PROFILE, "size": "9 x 9 x 9"},
            "groups": [{"segments": names}],
        }
    )
    assert size["status"] == "error"
    assert size["error_type"] == "invalid_input"
    assert "2 x 2 x 0.25" in size["message"]
    segment = await tools["add_structural_member"](
        {"sketch_name": "3DSketch1", **_PROFILE, "groups": [{"segments": ["Line9"]}]}
    )
    assert segment["status"] == "error"
    assert segment["error_type"] == "invalid_input"
    assert "Line1" in segment["message"]


@pytest.mark.asyncio
async def test_rotation_turns_the_profile(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    listed = await tools["list_weldment_profiles"](
        {"standard": "ansi inch", "profile_type": "rectangular tube"}
    )
    assert listed["status"] == "success", listed
    size = listed["data"]["standards"][0]["types"][0]["sizes"][0]
    extents = []
    for rotation in (0, 90):
        names = await _sketch(adapter, tools, [([0, 0, 0], [300, 0, 0])])
        member = await tools["add_structural_member"](
            {
                "sketch_name": "3DSketch1",
                "standard": "ansi inch",
                "profile_type": "rectangular tube",
                "size": size,
                "groups": [{"segments": names, "rotation_deg": rotation}],
            }
        )
        assert member["status"] == "success", member
        extents.append(_body_extents(adapter)[0])
        evidence(
            f"{size} rotated {rotation} deg: body box (dx, dy, dz) mm", extents[-1]
        )
        await adapter.close_model(False)
    evidence(f"rectangular tube {size} at 0 and 90 deg", extents)
    (dx0, dy0, dz0), (dx90, dy90, dz90) = extents
    assert dx0 == pytest.approx(300.0, abs=0.05)
    assert dy0 != pytest.approx(dz0, abs=0.5)
    assert (dy90, dz90) == (pytest.approx(dz0, abs=0.05), pytest.approx(dy0, abs=0.05))
