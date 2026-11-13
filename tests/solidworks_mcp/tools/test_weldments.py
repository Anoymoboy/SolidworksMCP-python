"""The weldment tools on the mock adapter (add-weldments phases 1-5)."""

from __future__ import annotations

import pytest

from solidworks_mcp.tools.weldments import (
    Add3DLineInput,
    AddEndCapInput,
    AddGussetInput,
    AddStructuralMemberInput,
    CreateWeldmentProfileInput,
    EditStructuralMemberInput,
    MemberGroupChange,
    StructuralMemberGroup,
    TrimExtendMembersInput,
    register_weldment_tools,
)


async def _tools(mcp_server) -> dict:  # noqa: ANN001
    return {t.name: t.fn for t in await mcp_server.list_tools()}


def test_inputs_validate() -> None:
    group = StructuralMemberGroup(segments=["Line1"])
    assert group.corner_treatment == "miter" and group.rotation_deg == 0
    for model, kwargs in (
        (Add3DLineInput, {"start_mm": [0, 0], "end_mm": [0, 0, 1]}),
        (StructuralMemberGroup, {"segments": []}),
        (StructuralMemberGroup, {"segments": ["L"], "corner_treatment": "butt"}),
        (StructuralMemberGroup, {"segments": ["L"], "gap_within_group_mm": -1}),
        (
            AddStructuralMemberInput,
            {"sketch_name": "S", "standard": "s", "profile_type": "t", "groups": []},
        ),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_registers_seventeen_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    assert await register_weldment_tools(mcp_server, mock_adapter, mock_config) == 17


@pytest.mark.asyncio
async def test_build_a_frame(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_weldment_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()

    listed = await tools["list_weldment_profiles"]()
    assert listed["status"] == "success"
    assert listed["message"] == "2 standard(s), 5 profile type(s)"

    opened = await tools["create_3d_sketch"]()
    assert opened["message"] == "Opened 3DSketch1"
    names = []
    for start, end in (([0, 0, 0], [100, 0, 0]), ([100, 0, 0], [100, 50, 0])):
        line = await tools["add_3d_line"]({"start_mm": start, "end_mm": end})
        assert line["status"] == "success", line
        names.append(line["data"]["segment_name"])
    await mock_adapter.exit_sketch()

    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            "standard": "iso",
            "profile_type": "square tube",
            "size": "20 x 20 x 2",
            "groups": [{"segments": names, "gap_within_group_mm": 1}],
        }
    )
    assert member["status"] == "success", member
    assert member["message"] == "Added square tube 20 x 20 x 2(1) (2 bodies)"


@pytest.mark.asyncio
async def test_errors_are_classified(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_weldment_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    unknown = await tools["list_weldment_profiles"]({"standard": "din"})
    assert unknown["status"] == "error"
    assert unknown["error_type"] == "invalid_input"
    await mock_adapter.create_part()
    await tools["create_3d_sketch"]()
    for end in ([1, 0, 0], [0, 1, 0], [0, 0, 1]):
        await tools["add_3d_line"]({"start_mm": [0, 0, 0], "end_mm": end})
    await mock_adapter.exit_sketch()
    branch = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            "standard": "iso",
            "profile_type": "square tube",
            "size": "20 x 20 x 2",
            "groups": [{"segments": ["Line1", "Line2", "Line3"]}],
        }
    )
    assert branch["error_type"] == "invalid_input"
    assert "Split the segments into groups" in branch["hint"]


def test_phase_2_inputs_validate() -> None:
    trim = TrimExtendMembersInput(
        corner_type="end_butt1",
        trim_points_mm=[[0, 0, 0]],
        boundary_points_mm=[[1, 1, 1]],
    )
    assert (trim.boundary, trim.gap_mm) == ("bodies", 0.0)
    cap = AddEndCapInput(face_point_mm=[0, 0, 0], thickness_mm=5)
    assert (cap.direction, cap.thickness_ratio, cap.offset_mm) == ("outward", 0.5, None)
    gusset = AddGussetInput(
        face_points_mm=[[0, 0, 0], [1, 1, 1]], leg1_mm=50, leg2_mm=50, thickness_mm=5
    )
    assert (gusset.profile, gusset.thickness_side, gusset.location) == (
        "triangular",
        "both",
        "mid",
    )
    for model, kwargs in (
        (
            TrimExtendMembersInput,
            {
                "corner_type": "butt",
                "trim_points_mm": [[0, 0, 0]],
                "boundary_points_mm": [[1, 1, 1]],
            },
        ),
        (
            AddEndCapInput,
            {"face_point_mm": [0, 0, 0], "thickness_mm": 5, "thickness_ratio": 1},
        ),
        (
            AddGussetInput,
            {
                "face_points_mm": [[0, 0, 0]],
                "leg1_mm": 50,
                "leg2_mm": 50,
                "thickness_mm": 5,
            },
        ),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_trim_cap_and_gusset_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_weldment_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    not_yet = await tools["add_end_cap"](
        {"face_point_mm": [0, 0, 0], "thickness_mm": 5}
    )
    assert not_yet["error_type"] == "wrong_document_type"
    await tools["create_3d_sketch"]()
    for end in ([100, 0, 0], [0, 100, 0]):
        await tools["add_3d_line"]({"start_mm": [0, 0, 0], "end_mm": end})
    await mock_adapter.exit_sketch()
    await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            "standard": "iso",
            "profile_type": "square tube",
            "size": "20 x 20 x 2",
            "groups": [{"segments": ["Line1", "Line2"], "corner_treatment": "none"}],
        }
    )
    trim = await tools["trim_extend_members"](
        {
            "corner_type": "end_butt2",
            "trim_points_mm": [[50, 10, 0]],
            "boundary_points_mm": [[10, 50, 0]],
            "gap_mm": 1,
        }
    )
    assert trim["message"] == "Added Trim/Extend1 (end_butt2)"
    cap = await tools["add_end_cap"]({"face_point_mm": [100, 0, 5], "thickness_mm": 3})
    assert cap["message"] == "Added End cap1"
    gusset = await tools["add_gusset"](
        {
            "face_points_mm": [[50, 10, 0], [10, 50, 0]],
            "leg1_mm": 30,
            "leg2_mm": 30,
            "thickness_mm": 3,
            "profile": "polygonal",
            "polygon_edge_mm": 10,
        }
    )
    assert gusset["message"] == "Added Gusset1"


def test_member_edit_inputs_validate() -> None:
    edit = EditStructuralMemberInput(feature_name="m(1)", size="3 x 3 x 0.25")
    assert edit.groups == []
    change = MemberGroupChange(group=1)
    assert change.corner_treatment is None and change.rotation_deg is None
    for kwargs in ({"group": 0}, {"group": 1, "corner_treatment": "butt"}):
        with pytest.raises(ValueError):
            MemberGroupChange(**kwargs)


@pytest.mark.asyncio
async def test_read_and_edit_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_weldment_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    await tools["create_3d_sketch"]()
    await tools["add_3d_line"]({"start_mm": [0, 0, 0], "end_mm": [100, 0, 0]})
    await mock_adapter.exit_sketch()
    built = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            "standard": "iso",
            "profile_type": "square tube",
            "size": "20 x 20 x 2",
            "groups": [{"segments": ["Line1"]}],
        }
    )
    name = built["data"]["feature"]
    read = await tools["get_structural_member"]({"feature_name": name})
    assert read["message"] == f"{name}: square tube 20 x 20 x 2, 1 group(s)"
    edited = await tools["edit_structural_member"](
        {
            "feature_name": name,
            "size": "40 x 40 x 4",
            "groups": [{"group": 1, "rotation_deg": 45}],
        }
    )
    assert (
        edited["message"]
        == "Edited square tube 40 x 40 x 4(1): square tube 40 x 40 x 4"
    )
    missing = await tools["edit_structural_member"]({"feature_name": "x", "size": "1"})
    assert missing["error_type"] == "invalid_input"
    nothing = await tools["edit_structural_member"]({"feature_name": name})
    assert nothing["error_type"] == "invalid_input"


@pytest.mark.parametrize("bad", ["a/b", " a", "a ", "x:y", ""])
def test_profile_names_are_validated(bad) -> None:
    with pytest.raises(ValueError):
        CreateWeldmentProfileInput(
            sketch_name="Sketch1", standard=bad, profile_type="t", size="s"
        )


@pytest.mark.asyncio
async def test_create_weldment_profile_tool(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_weldment_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    sketch = await mock_adapter.create_sketch("Front")
    await mock_adapter.exit_sketch()
    saved = await tools["create_weldment_profile"](
        {
            "sketch_name": sketch.data["name"],
            "standard": "mcp",
            "profile_type": "flat tube",
            "size": "40 x 20 x 3",
        }
    )
    assert saved["message"] == "Saved profile mcp / flat tube / 40 x 20 x 3"
    await mock_adapter.create_part()
    sketch = await mock_adapter.create_sketch("Front")
    await mock_adapter.exit_sketch()
    again = await tools["create_weldment_profile"](
        {
            "sketch_name": sketch.data["name"],
            "standard": "mcp",
            "profile_type": "flat tube",
            "size": "40 x 20 x 3",
        }
    )
    assert again["error_type"] == "invalid_input"


@pytest.mark.asyncio
async def test_cut_list_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_weldment_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    await mock_adapter.create_3d_sketch()
    await mock_adapter.add_3d_line([0, 0, 0], [300, 0, 0])
    await mock_adapter.exit_sketch()
    await mock_adapter.add_structural_member(
        "3DSketch1", "iso", "square tube", "20 x 20 x 2", [{"segments": ["Line1"]}]
    )
    listed = await tools["manage_cut_list"]({})
    assert listed["message"] == "Cut list: 1 folder(s)"
    name = listed["data"]["folders"][0]["name"]
    renamed = await tools["manage_cut_list"]({"folder": name, "rename_to": "Rail"})
    assert renamed["message"] == f"Cut list: 1 folder(s); renamed {name!r} to 'Rail'"
    missing = await tools["manage_cut_list"]({"folder": "nope", "exclude": True})
    assert missing["error_type"] == "invalid_input"

    await mock_adapter.create_drawing()
    await mock_adapter.create_drawing_view({"model_path": "C:/rail.sldprt"})
    table = await tools["insert_weldment_cut_list"]({"view_name": "Drawing View1"})
    assert (
        table["message"] == "Inserted a cut list table with 1 row(s) for Drawing View1"
    )
    await mock_adapter.create_part()
    empty = await tools["manage_cut_list"]({})
    assert empty["error_type"] == "wrong_document_type"


@pytest.mark.asyncio
async def test_benchmark_gap_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_weldment_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    await tools["create_3d_sketch"]({})
    await tools["add_3d_line"]({"start_mm": [0, 0, 0], "end_mm": [100, 0, 0]})
    arc = await tools["add_3d_arc"](
        {"start_mm": [100, 0, 0], "through_mm": [150, 0, -50], "end_mm": [100, 0, -100]}
    )
    assert arc["message"] == f"Added Arc1 ({round(50 * 3.141592653589793, 6)} mm)"
    await tools["add_3d_line"]({"start_mm": [0, 0, 0], "end_mm": [0, 200, 0]})
    await mock_adapter.exit_sketch()
    lengths = await tools["get_sketch_lengths"]({"sketch_name": "3DSketch1"})
    assert lengths["message"].startswith("3DSketch1: 3 segment(s), ")
    member = await tools["add_structural_member"](
        {
            "sketch_name": "3DSketch1",
            "standard": "iso",
            "profile_type": "square tube",
            "size": "20 x 20 x 2",
            "groups": [
                {"segments": ["Line1", "Arc1"], "corner_treatment": "butt2"},
                {
                    "segments": ["Line2"],
                    "align_with_segment": "Line1",
                    "align_axis": "vertical",
                },
            ],
        }
    )
    assert member["status"] == "success", member
    cut = await tools["trim_members_to_plane"](
        {
            "member_points_mm": [[10, 100, 0]],
            "point_mm": [0, 150, 0],
            "normal": [0, -1, 0],
        }
    )
    assert cut["message"] == "Cut 1 member(s) at Plane1 (SurfaceCut1)"
    corner = await tools["miter_corner"](
        {"sketch_name": "3DSketch1", "segments": ["Line1", "Line2"]}
    )
    assert corner["message"] == "Mitred 2 members at [0.0, 0.0, 0.0]"
    mass = await tools["get_body_mass_properties"]({"body_points_mm": [[0, 150, 0]]})
    assert mass["message"] == f"1 body(ies): {mass['data']['total']['mass_g']} g"
    every = await tools["get_body_mass_properties"]({})
    assert len(every["data"]["bodies"]) == 3
    refused = await tools["trim_extend_members"](
        {
            "corner_type": "end_trim",
            "trim_points_mm": [[0, 0, 0]],
            "boundary_points_mm": [[1, 1, 1]],
        }
    )
    assert refused["error_type"] == "invalid_input"
    bad_arc = await tools["miter_corner"](
        {"sketch_name": "3DSketch1", "segments": ["Line1", "Arc1"]}
    )
    assert bad_arc["error_type"] == "invalid_input"
