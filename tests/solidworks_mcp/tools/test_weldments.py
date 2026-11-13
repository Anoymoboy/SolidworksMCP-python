"""The weldment tools on the mock adapter (add-weldments phase 1)."""

from __future__ import annotations

import pytest

from solidworks_mcp.tools.weldments import (
    Add3DLineInput,
    AddStructuralMemberInput,
    StructuralMemberGroup,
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
        (StructuralMemberGroup, {"segments": ["L"], "corner_treatment": "butt1"}),
        (StructuralMemberGroup, {"segments": ["L"], "gap_within_group_mm": -1}),
        (
            AddStructuralMemberInput,
            {"sketch_name": "S", "standard": "s", "profile_type": "t", "groups": []},
        ),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_registers_four_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    assert await register_weldment_tools(mcp_server, mock_adapter, mock_config) == 4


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
