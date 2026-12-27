"""The list_faces tool on the mock adapter (add-list-faces)."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.modeling import ListFacesInput, register_modeling_tools


async def _tool(mcp_server, name: str):  # noqa: ANN001, ANN202
    return next(t.fn for t in await mcp_server.list_tools() if t.name == name)


async def _drilled_block(adapter) -> None:  # noqa: ANN001
    await adapter.create_part()
    await adapter.create_sketch("Front")
    await adapter.add_rectangle(0, 0, 10, 10)
    await adapter.add_circle(5, 5, 2)
    await adapter.exit_sketch()
    await adapter.create_extrusion(ExtrusionParameters(depth=10))


def test_input_normalises_and_validates() -> None:
    assert ListFacesInput(surface_type=" Cylinder ").surface_type == ["cylinder"]
    assert ListFacesInput().limit == 200
    for kwargs, fragment in (
        ({"surface_type": ["blob"]}, "Unknown surface_type"),
        ({"min_area_mm2": -5}, "min_area_mm2"),
        ({"limit": 0}, "limit"),
    ):
        with pytest.raises(ValueError, match=fragment):
            ListFacesInput(**kwargs)


@pytest.mark.asyncio
async def test_list_faces_tool_paths(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tool = await _tool(mcp_server, "list_faces")

    no_part = await tool()
    assert no_part["status"] == "error" and "No active model" in no_part["message"]

    await _drilled_block(mock_adapter)
    everything = await tool()
    assert everything["status"] == "success"
    assert everything["message"] == "Listed 7 of 7 face(s): 6 plane, 1 cylinder"
    assert everything["data"]["faces"][6]["convexity"] == "internal"
    assert "execution_time" in everything

    capped = await tool({"limit": 3})
    assert capped["message"].endswith("(truncated - raise `limit` or filter)")

    holes = await tool({"surface_type": ["cylinder"]})
    assert holes["message"] == "Listed 1 of 1 face(s): 1 cylinder"
    as_text = await tool({"surface_type": "Cylinder"})
    assert as_text["message"] == holes["message"]

    nothing = await tool({"min_area_mm2": 1e6})
    assert nothing["message"] == "Listed 0 of 0 face(s): none"

    bad = await tool({"surface_type": ["blob"]})
    assert bad["status"] == "error" and bad["message"].startswith("Invalid input")


@pytest.mark.asyncio
async def test_a_listed_point_round_trips_through_select_face_edges(
    mcp_server,
    mock_adapter,
    mock_config,  # noqa: ANN001
) -> None:
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    await _drilled_block(mock_adapter)
    listed = (await (await _tool(mcp_server, "list_faces"))())["data"]["faces"]
    ring = next(f for f in listed if f["loop_count"] == 2 and f["surface"] == "plane")

    selected = await (await _tool(mcp_server, "select_face_edges"))(
        {"point": ring["point_on_face_mm"]}
    )

    assert selected["status"] == "success"
    assert selected["data"]["face"]["normal"] == ring["normal"]


@pytest.mark.asyncio
async def test_the_tool_is_read_only_and_stable(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tool = next(t for t in await mcp_server.list_tools() if t.name == "list_faces")

    assert tool.annotations is not None and tool.annotations.read_only_hint is True
    # stable since tests/live/test_live_sw_list_faces.py passed: no level opener
    assert (tool.description or "").startswith("List the faces of the active part")
    assert "level:stable" in tool.tags
