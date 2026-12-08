"""The create_material and delete_material tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.engineering_data import register_engineering_data_tools


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_engineering_data_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    made = await tools["create_material"](
        {"name": "Test Alloy", "density_kg_m3": 2000, "yield_strength_mpa": 150}
    )
    unapplied = await tools["create_material"](
        {"name": "Spare", "based_on": "ABS", "apply": False}
    )
    deleted = await tools["delete_material"]({"name": "Spare"})
    missing = await tools["create_material"]({"name": "Nothing"})
    mine = await tools["delete_material"]({"name": "A", "library": "Custom Materials"})

    assert made["status"] == "success"
    assert made["message"] == (
        "Wrote Test Alloy to MCP Materials and assigned it; density 2000.0 kg/m^3"
    )
    assert made["data"]["properties"] == {
        "density_kg_m3": 2000.0,
        "yield_strength_mpa": 150.0,
    }
    assert unapplied["message"] == "Wrote Spare to MCP Materials"
    assert deleted["message"] == "Deleted Spare from MCP Materials"
    assert missing["error_type"] == "invalid_input"
    assert mine["error_type"] == "invalid_input"
