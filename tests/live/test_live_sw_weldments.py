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


# ---- phase 2: Trim/Extend, end caps, gussets ---------------------------------------
#
# The L: Line1 (0,0,0)-(400,0,0) and Line2 (0,0,0)-(0,300,0) in the same square
# tube. The x member's +y side face is at y = 25.4, the y member's +x side face
# at x = 25.4 (points on them name the members).
_L = [([0, 0, 0], [400, 0, 0]), ([0, 0, 0], [0, 300, 0])]
_X_MEMBER = [200, 25.4, 0]
_Y_MEMBER = [25.4, 150, 0]


async def _l_frame(adapter: Any, tools: dict[str, Any], corner: str) -> None:
    names = await _sketch(adapter, tools, _L)
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            **_PROFILE,
            "groups": [{"segments": names, "corner_treatment": corner}],
        }
    )
    assert member["status"] == "success", member


def _show(adapter: Any) -> None:
    """Isometric and zoomed to fit, so a demo frame shows the whole part."""
    model = adapter.currentModel

    def _view() -> None:
        adapter._set_view_orientation(model, "isometric", 7)
        adapter._zoom_to_fit(model)

    adapter._handle_com_operation("show_part", _view)


def _volume_added(data: dict[str, Any]) -> float:
    return data["volume_mm3"] - data["volume_before_mm3"]


@pytest.mark.asyncio
async def test_butt_joint_with_and_without_a_gap(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    for gap, x_length in ((0, 374.6), (2, 372.6)):
        await _l_frame(adapter, tools, "none")
        trim = await tools["trim_extend_members"](
            {
                "corner_type": "end_butt1",
                "trim_points_mm": [_X_MEMBER],
                "boundary_points_mm": [_Y_MEMBER],
                "gap_mm": gap,
            }
        )
        _show(adapter)
        evidence(f"trim_extend_members end_butt1, gap {gap} mm", trim)
        assert trim["status"] == "success", trim
        evidence(f"butt joint lengths, gap {gap} mm", _lengths(trim["data"]))
        # The y member runs through the corner (300 + 25.4); the x member stops
        # at its face (400 - 25.4), less the gap.
        assert _lengths(trim["data"]) == [
            (1, pytest.approx(325.4, abs=0.05)),
            (1, pytest.approx(x_length, abs=0.05)),
        ]
        await adapter.close_model(False)


@pytest.mark.asyncio
async def test_end_trim_cuts_an_overshooting_member(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    names = await _sketch(
        adapter, tools, [([0, 0, 0], [0, 300, 0]), ([-100, 150, 0], [400, 150, 0])]
    )
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            **_PROFILE,
            "groups": [{"segments": [names[0]]}, {"segments": [names[1]]}],
        }
    )
    assert member["status"] == "success", member
    trim = await tools["trim_extend_members"](
        {
            "corner_type": "end_trim",
            "trim_points_mm": [[300, 175.4, 0]],
            "boundary_points_mm": [[0, 50, 25.4]],
        }
    )
    _show(adapter)
    evidence("trim_extend_members end_trim through the post", trim)
    assert trim["status"] == "success", trim
    # The bar loses the 50.8 mm it shared with the post and splits in two.
    assert trim["data"]["body_count"] == 3
    # x extents: the post (50.8), the offcut (-100..-25.4) and the bar (25.4..400).
    x_extents = sorted(e[0] for e in _body_extents(adapter))
    evidence("x extent of each body after the end trim (mm)", x_extents)
    assert x_extents == [
        pytest.approx(50.8, abs=0.05),
        pytest.approx(74.6, abs=0.05),
        pytest.approx(374.6, abs=0.05),
    ]

    gap = await tools["trim_extend_members"](
        {
            "corner_type": "end_trim",
            "trim_points_mm": [[300, 175.4, 0]],
            "boundary_points_mm": [[0, 50, 25.4]],
            "gap_mm": 1,
        }
    )
    assert gap["status"] == "error"
    assert gap["error_type"] == "invalid_input"


@pytest.mark.asyncio
async def test_end_cap_outward_inset_3_mm(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    names = await _sketch(adapter, tools, [([0, 0, 0], [300, 0, 0])])
    member = await tools["add_structural_member"](
        {"sketch_name": "3DSketch1", **_PROFILE, "groups": [{"segments": names}]}
    )
    assert member["status"] == "success", member
    cap = await tools["add_end_cap"](
        {"face_point_mm": [300, 0, 20], "thickness_mm": 5, "offset_mm": 3}
    )
    _show(adapter)
    evidence("add_end_cap 5 mm, inset 3 mm", cap)
    assert cap["status"] == "success", cap
    added = _volume_added(cap["data"])
    evidence("end cap volume added (mm3), expected (50.8 - 6)^2 x 5 = 10035.2", added)
    assert added == pytest.approx(10035.2, abs=0.5)
    assert cap["data"]["body_count"] == 2
    assert (5.0, 44.8, 44.8) in _body_extents(adapter)


@pytest.mark.asyncio
async def test_gussets_in_a_mitred_corner(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _l_frame(adapter, tools, "miter")
    triangle = await tools["add_gusset"](
        {
            "face_points_mm": [[100, 25.4, 0], [25.4, 100, 0]],
            "leg1_mm": 50,
            "leg2_mm": 50,
            "thickness_mm": 5,
        }
    )
    _show(adapter)
    evidence("add_gusset triangular 50 x 50 x 5", triangle)
    assert triangle["status"] == "success", triangle
    evidence(
        "triangular gusset volume (mm3), expected 50 x 50 / 2 x 5 = 6250",
        _volume_added(triangle["data"]),
    )
    assert _volume_added(triangle["data"]) == pytest.approx(6250.0, abs=0.5)
    # Centred on the members' mid-plane: 5 mm thick, z -2.5..2.5.
    assert (50.0, 50.0, 5.0) in _body_extents(adapter)

    polygon = await tools["add_gusset"](
        {
            "face_points_mm": [[100, 25.4, 0], [25.4, 100, 0]],
            "leg1_mm": 50,
            "leg2_mm": 50,
            "thickness_mm": 5,
            "profile": "polygonal",
            "polygon_edge_mm": 20,
            "location": "end",
        }
    )
    _show(adapter)
    evidence("add_gusset polygonal, 20 mm edge, at the end", polygon)
    assert polygon["status"] == "success", polygon
    evidence(
        "polygonal gusset volume (mm3), expected (2500 - 30^2/2) x 5 = 10250",
        _volume_added(polygon["data"]),
    )
    assert _volume_added(polygon["data"]) == pytest.approx(10250.0, abs=0.5)


@pytest.mark.asyncio
async def test_phase_2_tools_need_a_weldment(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    cap = await tools["add_end_cap"]({"face_point_mm": [0, 0, 0], "thickness_mm": 5})
    evidence("add_end_cap on a plain part", cap)
    assert cap["status"] == "error"
    assert cap["error_type"] == "wrong_document_type"
    assert "add_structural_member" in cap["hint"]


# ---- phase 3: reading and editing a member -----------------------------------------


async def _framed_member(adapter: Any, tools: dict[str, Any]) -> str:
    """The mitred frame with its leg; the member feature's name."""
    names = await _sketch(adapter, tools, [*_RECTANGLE, _LEG])
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            **_PROFILE,
            "groups": [{"segments": names[:4]}, {"segments": [names[4]]}],
        }
    )
    assert member["status"] == "success", member
    return member["data"]["feature"]


@pytest.mark.asyncio
async def test_a_bigger_tube_lengthens_the_members(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    name = await _framed_member(adapter, tools)
    read = await tools["get_structural_member"]({"feature_name": name})
    evidence("get_structural_member before the edit", read)
    assert read["data"]["size"] == "2 x 2 x 0.25"
    assert [g["segments"] for g in read["data"]["groups"]] == [
        ["Line1", "Line2", "Line3", "Line4"],
        ["Line5"],
    ]

    edited = await tools["edit_structural_member"](
        {"feature_name": name, "size": "3 x 3 x 0.25"}
    )
    _show(adapter)
    evidence("edit_structural_member size 3 x 3 x 0.25", edited)
    assert edited["status"] == "success", edited
    assert edited["data"]["size"] == "3 x 3 x 0.25"
    assert edited["data"]["renamed_from"] == name
    # The edit's stray copy of the profile sketch is gone (pitfall #43).
    assert len(edited["data"]["removed_stray_sketches"]) == 1
    # 76.2 mm tube: mitred members are the sketch length + 76.2; the leg
    # stops at the frame's top face (400 - 38.1).
    evidence("member lengths with 3 x 3 tube", _lengths(edited["data"]))
    assert _lengths(edited["data"]) == [
        (1, pytest.approx(361.9, abs=0.05)),
        (2, pytest.approx(376.2, abs=0.05)),
        (2, pytest.approx(576.2, abs=0.05)),
    ]


@pytest.mark.asyncio
async def test_group_edits_change_gaps_and_rotation(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    name = await _framed_member(adapter, tools)
    edited = await tools["edit_structural_member"](
        {
            "feature_name": name,
            "groups": [
                {"group": 1, "gap_within_group_mm": 5},
                {"group": 2, "gap_other_groups_mm": 10, "rotation_deg": 45},
            ],
        }
    )
    _show(adapter)
    evidence("edit_structural_member gaps and rotation", edited)
    assert edited["status"] == "success", edited
    assert edited["data"]["renamed_from"] is None
    leg = edited["data"]["groups"][1]
    assert (leg["gap_other_groups_mm"], leg["rotation_deg"]) == (
        pytest.approx(10.0),
        pytest.approx(45.0),
    )
    # The same lengths as building with these gaps (test_gaps_shorten_the_members).
    evidence("member lengths after the gap edit", _lengths(edited["data"]))
    assert _lengths(edited["data"]) == [
        (1, pytest.approx(364.6, abs=0.05)),
        (2, pytest.approx(343.73, abs=0.05)),
        (2, pytest.approx(543.73, abs=0.05)),
    ]


@pytest.mark.asyncio
async def test_a_new_profile_and_refused_edits(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    name = await _framed_member(adapter, tools)
    edited = await tools["edit_structural_member"](
        {
            "feature_name": name,
            "standard": "ansi inch",
            "profile_type": "rectangular tube",
            "size": "3 x 2 x 0.25",
        }
    )
    _show(adapter)
    evidence("edit_structural_member to rectangular tube 3 x 2 x 0.25", edited)
    assert edited["status"] == "success", edited
    assert edited["data"]["profile_type"] == "rectangular tube"
    assert {m["description"] for m in edited["data"]["members"]} == {
        "TUBE, RECTANGULAR 76.20 X 50.80 X 6.35"
    }
    name = edited["data"]["feature"]

    bad_size = await tools["edit_structural_member"](
        {"feature_name": name, "size": "9 x 9 x 9"}
    )
    evidence("edit_structural_member with a size the profile lacks", bad_size)
    assert bad_size["error_type"] == "invalid_input"
    assert "3 x 2 x 0.25" in bad_size["message"]
    bad_group = await tools["edit_structural_member"](
        {"feature_name": name, "groups": [{"group": 3, "rotation_deg": 10}]}
    )
    assert bad_group["error_type"] == "invalid_input"
    after = await tools["get_structural_member"]({"feature_name": name})
    assert after["data"]["size"] == "3 x 2 x 0.25"


# ---- phase 4: custom profiles and an advanced weldment part ------------------------
#
# The custom profile: a 40 x 20 mm rectangle around the origin with a 34 x 14
# mm rectangle inside (a 3 mm wall tube), filed under a throwaway standard that
# each test removes from the library before and after.
_CUSTOM = {
    "standard": "mcp-live-test",
    "profile_type": "flat tube",
    "size": "40 x 20 x 3",
}


def _clean_custom_standard(adapter: Any) -> None:
    import os
    import shutil

    root = adapter._wm_library_root()
    shutil.rmtree(os.path.join(root, _CUSTOM["standard"]), ignore_errors=True)


async def _save_custom_profile(adapter: Any, tools: dict[str, Any]) -> dict[str, Any]:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert sketch.is_success, sketch.error
    assert (await adapter.add_rectangle(-20, -10, 20, 10)).is_success
    assert (await adapter.add_rectangle(-17, -7, 17, 7)).is_success
    assert (await adapter.exit_sketch()).is_success
    saved = await tools["create_weldment_profile"](
        {"sketch_name": sketch.data, **_CUSTOM}
    )
    assert saved["status"] == "success", saved
    return saved


@pytest.mark.asyncio
async def test_a_custom_profile_builds_a_member(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    _clean_custom_standard(adapter)
    try:
        saved = await _save_custom_profile(adapter, tools)
        evidence("create_weldment_profile flat tube 40 x 20 x 3", saved)
        assert saved["data"]["description"] == "FLAT TUBE 40 X 20 X 3"
        assert saved["data"]["profile_document_closed"] is True
        listed = await tools["list_weldment_profiles"](
            {"standard": _CUSTOM["standard"]}
        )
        assert listed["data"]["standards"][0]["types"][0]["sizes"] == ["40 x 20 x 3"]

        names = await _sketch(adapter, tools, [([0, 0, 0], [300, 0, 0])])
        member = await tools["add_structural_member"](
            {"sketch_name": "3DSketch1", **_CUSTOM, "groups": [{"segments": names}]}
        )
        _show(adapter)
        evidence("add_structural_member with the custom profile", member)
        assert member["status"] == "success", member
        # (40 x 20 - 34 x 14) x 300
        assert member["data"]["volume_mm3"] == pytest.approx(97200.0, abs=0.5)
        assert member["data"]["members"][0]["description"] == "FLAT TUBE 40 X 20 X 3"

        await adapter.close_model(False)
        assert (await adapter.create_part()).is_success
        sketch = await adapter.create_sketch("Front")
        assert (await adapter.add_rectangle(-20, -10, 20, 10)).is_success
        assert (await adapter.exit_sketch()).is_success
        duplicate = await tools["create_weldment_profile"](
            {"sketch_name": sketch.data, **_CUSTOM}
        )
        evidence("create_weldment_profile again without overwrite", duplicate)
        assert duplicate["error_type"] == "invalid_input"
    finally:
        _clean_custom_standard(adapter)


@pytest.mark.asyncio
async def test_an_advanced_weldment_part(scratch):
    """A frame, legs in a custom profile, and a top plate: three cut list kinds."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    _clean_custom_standard(adapter)
    try:
        await _save_custom_profile(adapter, tools)
        # Legs run down from the frame's underside (z = -25.4) at each corner.
        legs = [
            ([x, y, -25.4], [x, y, -400])
            for x, y in ((0, 0), (500, 0), (500, 300), (0, 300))
        ]
        names = await _sketch(adapter, tools, [*_RECTANGLE, *legs])
        frame = await tools["add_structural_member"](
            {
                "sketch_name": "3DSketch1",
                **_PROFILE,
                "groups": [{"segments": names[:4]}],
            }
        )
        assert frame["status"] == "success", frame
        leg_member = await tools["add_structural_member"](
            {
                "sketch_name": "3DSketch1",
                **_CUSTOM,
                "groups": [{"segments": names[4:]}],
            }
        )
        assert leg_member["status"] == "success", leg_member

        # A 6 mm top plate on the frame's top face, kept as its own body.
        plane = await adapter.create_reference_plane("Front Plane", offset=25.4)
        assert plane.is_success, plane.error
        plate_sketch = await adapter.create_sketch(plane.data["name"])
        assert plate_sketch.is_success, plate_sketch.error
        assert (await adapter.add_rectangle(0, 0, 500, 300)).is_success
        assert (await adapter.exit_sketch()).is_success
        plate = await adapter.create_extrusion(
            ExtrusionParameters(
                depth=6.0, merge_result=False, sketch_name=plate_sketch.data
            )
        )
        assert plate.is_success, plate.error

        cut = await adapter.get_cut_list_properties()
        assert cut.is_success, cut.error
        from solidworks_mcp.adapters.solidworks.weldments import member_lengths

        folders = member_lengths(cut.data["cut_lists"])
        _show(adapter)
        evidence(
            "advanced weldment cut list (folder, quantity, length)",
            [
                (f["description"] or f["folder"], f["quantity"], f["length_mm"])
                for f in folders
            ],
        )
        assert len(_body_extents(adapter)) == 9
        by_description = {f["description"]: f for f in folders}
        legs_folder = by_description["FLAT TUBE 40 X 20 X 3"]
        assert legs_folder["quantity"] == 4
        assert legs_folder["length_mm"] == pytest.approx(374.6, abs=0.05)
        assert sum(f["quantity"] for f in folders) == 9
        # The plate sits on the frame: z 25.4..31.4, 500 x 300.
        assert (500.0, 300.0, 6.0) in _body_extents(adapter)
    finally:
        _clean_custom_standard(adapter)


# ---- Phase 5: cut list folders and the drawing cut list table -----------------------


async def _frame_with_leg(adapter: Any, tools: dict[str, Any]) -> list[str]:
    """The mitred frame plus the leg; its three cut list folder names."""
    names = await _sketch(adapter, tools, [*_RECTANGLE, _LEG])
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            **_PROFILE,
            "groups": [{"segments": names[:4]}, {"segments": names[4:]}],
        }
    )
    assert member["status"] == "success", member
    listed = await tools["manage_cut_list"]({})
    assert listed["status"] == "success", listed
    return [f["name"] for f in listed["data"]["folders"]]


def _expand_cut_list(adapter: Any) -> None:
    """Open the Cut list folder in the FeatureManager tree, for the demo."""
    from solidworks_mcp.adapters.solidworks.weldments import _flag

    def _expand() -> None:
        manager = _flag(adapter.currentModel.FeatureManager, "GetFeatureTreeRootItem2")
        item = _flag(manager.GetFeatureTreeRootItem2(1), "GetFirstChild")
        child = item.GetFirstChild()
        while child is not None:
            child = _flag(child, "GetNext")
            if str(child.Text).lower().startswith("cut list"):
                child.Expanded = True
                return
            child = child.GetNext()

    adapter._handle_com_operation("expand_cut_list", _expand)


def _folder_rows(data: dict[str, Any]) -> list[tuple[Any, ...]]:
    return [
        (f["name"], f["quantity"], f["length_mm"], f["excluded"])
        for f in data["folders"]
    ]


@pytest.mark.asyncio
async def test_cut_list_folders_are_renamed_described_and_excluded(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    names = await _frame_with_leg(adapter, tools)
    assert len(names) == 3

    changed = await tools["manage_cut_list"](
        {
            "folder": names[0],
            "rename_to": "Long rails",
            "properties": {"FINISH": "PAINT BLACK"},
        }
    )
    assert changed["status"] == "success", changed
    excluded = await tools["manage_cut_list"]({"folder": names[2], "exclude": True})
    assert excluded["status"] == "success", excluded
    _show(adapter)
    _expand_cut_list(adapter)
    evidence(
        "cut list folders (name, qty, length, excluded)", _folder_rows(excluded["data"])
    )
    evidence(
        "the renamed folder's FINISH", changed["data"]["folder"]["properties"]["FINISH"]
    )
    assert _folder_rows(excluded["data"]) == [
        ("Long rails", 2, 550.8, False),
        (names[1], 2, 350.8, False),
        (names[2], 1, 374.6, True),
    ]
    assert changed["data"]["folder"]["properties"]["FINISH"] == "PAINT BLACK"

    # The rename survives a rebuild and a cut list update.
    assert (await adapter.rebuild_model()).is_success
    again = await tools["manage_cut_list"]({"automatic": False})
    assert again["data"]["automatic"] is False
    assert again["data"]["folders"][0]["name"] == "Long rails"
    back = await tools["manage_cut_list"]({"automatic": True})
    assert back["data"]["automatic"] is True

    duplicate = await tools["manage_cut_list"](
        {"folder": "long rails", "rename_to": names[1]}
    )
    missing = await tools["manage_cut_list"]({"folder": "Legs", "exclude": True})
    evidence("a duplicate name and an unknown folder", [duplicate, missing])
    assert duplicate["error_type"] == "invalid_input"
    assert missing["error_type"] == "invalid_input"
    assert "Long rails" in missing["message"]


@pytest.mark.asyncio
async def test_the_drawing_cut_list_table(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    names = await _frame_with_leg(adapter, tools)
    await tools["manage_cut_list"]({"folder": names[2], "exclude": True})
    part = str(tmp_path / "cut_list_frame.SLDPRT")
    assert (await adapter.save_file(part)).is_success
    scratch.written_files.append(part)

    assert (await adapter.create_drawing()).is_success
    view = await adapter.create_drawing_view(
        {"model_path": part, "orientation": "isometric"}
    )
    assert view.is_success, view.error
    table = await tools["insert_weldment_cut_list"]({"view_name": view.data["name"]})
    adapter._handle_com_operation(
        "show_sheet", lambda: adapter._zoom_to_fit(adapter.currentModel)
    )
    evidence("cut list table", table.get("data"))
    assert table["status"] == "success", table
    data = table["data"]
    assert data["columns"] == ["ITEM NO.", "QTY.", "DESCRIPTION", "LENGTH"]
    # The excluded leg has no row.
    assert data["rows"] == [
        ["1", "2", "TUBE, SQUARE 50.80 X 50.80 X 6.35", "550.8"],
        ["2", "2", "TUBE, SQUARE 50.80 X 50.80 X 6.35", "350.8"],
    ]
    box = data["table_box_mm"]
    assert box and box[0] >= 0 and box[1] >= 0, box

    missing = await tools["insert_weldment_cut_list"]({"view_name": "Drawing View9"})
    evidence("an unknown view", missing)
    assert missing["error_type"] == "not_found"


# ---- Close-out: an benchmark-style weldment, end to end -----------------------------------


@pytest.mark.asyncio
async def test_benchmark_style_table_frame(scratch, tmp_path):
    """A weldment-benchmark-style question, built only through the tools.

    A 500 x 300 mitred top frame 400 mm up (Y is up), with four legs down from
    its corners to the floor, all ANSI inch square tube 2 x 2 x 0.25; a 5 mm
    end cap, inset 3 mm, on each foot; AISI 1020. Asked: the cut list and the
    mass, the end caps' folder named and described, and the cut list table on
    a drawing. A miter keeps the volume of a straight member of the sketch length,
    so the tube volume is the section area times 2 x 500 + 2 x 300 + 4 x 374.6.
    """
    adapter = scratch.adapter
    tools = await _tools(adapter)
    corners = [(0, 0), (500, 0), (500, 300), (0, 300)]
    top = [
        ([x1, 400, z1], [x2, 400, z2])
        for (x1, z1), (x2, z2) in zip(corners, corners[1:] + corners[:1], strict=True)
    ]
    legs = [([x, 400, z], [x, 0, z]) for x, z in corners]
    names = await _sketch(adapter, tools, [*top, *legs])
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            **_PROFILE,
            "groups": [{"segments": names[:4]}, {"segments": names[4:]}],
        }
    )
    assert member["status"] == "success", member
    assert _lengths(member["data"]) == [
        (2, pytest.approx(350.8, abs=0.05)),
        (2, pytest.approx(550.8, abs=0.05)),
        (4, pytest.approx(374.6, abs=0.05)),
    ]
    applied = await adapter.set_material("AISI 1020")
    assert applied.is_success, applied.error
    tubes = await adapter.get_mass_properties()
    assert tubes.is_success, tubes.error

    caps = []
    for x, z in corners:
        cap = await tools["add_end_cap"](
            {"face_point_mm": [x, 0, z + 22], "thickness_mm": 5, "offset_mm": 3}
        )
        assert cap["status"] == "success", cap
        caps.append(round(_volume_added(cap["data"]), 1))
    evidence("end cap volumes (mm3), expected 10035.2 each", caps)
    assert caps == [pytest.approx(10035.2, abs=0.5)] * 4

    mass = await adapter.get_mass_properties()
    assert mass.is_success, mass.error
    density = float(tubes.data.mass) / float(tubes.data.volume)
    cap_mass = float(mass.data.mass) - float(tubes.data.mass)
    area = float(tubes.data.volume) / (2 * 500 + 2 * 300 + 4 * 374.6)
    listed = await tools["manage_cut_list"]({})
    assert listed["status"] == "success", listed
    # The caps' folder has no length and no description: name and describe it.
    caps_folder = next(f for f in listed["data"]["folders"] if f["length_mm"] is None)
    listed = await tools["manage_cut_list"](
        {
            "folder": caps_folder["name"],
            "rename_to": "End caps",
            "properties": {"DESCRIPTION": "END CAP 44.8 X 44.8 X 5"},
        }
    )
    assert listed["status"] == "success", listed
    _show(adapter)
    _expand_cut_list(adapter)
    evidence(
        "benchmark answers",
        {
            "cut list (name, qty, length)": [
                r[:3] for r in _folder_rows(listed["data"])
            ],
            "body count": member["data"]["body_count"] + 4,
            "mass kg": round(float(mass.data.mass), 3),
            "tube section area (volume / length)": round(area, 1),
        },
    )
    # The section: the 50.8 square less the 38.1 square (1129.03 mm2), less
    # the rounded corners, outer radius 2t = 12.7 and inner t = 6.35:
    # 1129.03 - (4 - pi)(12.7^2 - 6.35^2) = 1025.19 mm2.
    assert area == pytest.approx(1025.19, abs=0.1)
    # The answer: (1025.19 x 3098.4 + 4 x 10035.2) mm3 of AISI 1020 = 25.41 kg.
    assert float(mass.data.mass) == pytest.approx(25.41, abs=0.01)
    # The caps are the same steel: 4 x 10035.2 mm3 at the tubes' density.
    assert density == pytest.approx(7.9e-6, rel=0.01)  # kg/mm3
    assert cap_mass == pytest.approx(4 * 10035.2 * density, rel=0.01)
    assert sorted(r[1] for r in _folder_rows(listed["data"])) == [2, 2, 4, 4]
    assert "End caps" in [r[0] for r in _folder_rows(listed["data"])]

    part = str(tmp_path / "benchmark_table_frame.SLDPRT")
    assert (await adapter.save_file(part)).is_success
    scratch.written_files.append(part)
    assert (await adapter.create_drawing()).is_success
    view = await adapter.create_drawing_view(
        {"model_path": part, "orientation": "isometric"}
    )
    assert view.is_success, view.error
    table = await tools["insert_weldment_cut_list"]({"view_name": view.data["name"]})
    adapter._handle_com_operation(
        "show_sheet", lambda: adapter._zoom_to_fit(adapter.currentModel)
    )
    evidence("benchmark cut list table rows", table.get("data", {}).get("rows"))
    assert table["status"] == "success", table
    tube = "TUBE, SQUARE 50.80 X 50.80 X 6.35"
    assert sorted(r[1:] for r in table["data"]["rows"]) == [
        ["2", tube, "350.8"],
        ["2", tube, "550.8"],
        ["4", "END CAP 44.8 X 44.8 X 5", ""],
        ["4", tube, "374.6"],
    ]
