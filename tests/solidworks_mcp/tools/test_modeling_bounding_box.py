"""The bounding box tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.modeling import register_modeling_tools


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    tool = tools["add_bounding_box"]

    best = await tool()
    second = await tool({"plane": "Top Plane"})

    assert best["message"] == (
        "Bounding Box (best fit): 10.0 x 10.0 x 10.0 mm, 1000.0 mm^3"
    )
    assert second["status"] == "error" and second["error_type"] == "invalid_input"
    assert (await mock_adapter.delete_feature("Bounding Box")).is_success
    square = await tool({"plane": "Right"})
    assert square["message"].startswith("Bounding Box (square to Right Plane)")
