"""The cast_rays tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.engineering_data import register_engineering_data_tools


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_engineering_data_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    result = await tools["cast_rays"](
        {
            "rays": [
                {"origin_mm": [20, 15, 10], "direction": [0, 1, 0]},
                {"origin_mm": [100, 100, 100], "direction": [1, 0, 0]},
            ]
        }
    )
    zero = await tools["cast_rays"](
        {"rays": [{"origin_mm": [0, 0, 0], "direction": [0, 0, 0]}]}
    )

    assert result["message"] == "Cast 2 ray(s): 1 hit(s)"
    assert result["data"]["rays"][0]["starts_inside"] is True
    assert zero["error_type"] == "invalid_input"
