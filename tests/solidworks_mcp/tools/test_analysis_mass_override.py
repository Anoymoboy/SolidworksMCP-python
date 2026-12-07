"""The mass override tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.analysis import register_analysis_tools


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_analysis_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    tool = tools["override_mass_properties"]

    both = await tool({"mass_kg": 1.25, "center_of_mass_mm": [10, 20, 30]})
    cleared = await tool({"clear": True})
    nothing = await tool({})
    mixed = await tool({"clear": True, "mass_kg": 2})

    assert both["message"] == (
        "The model now reports 1.25 kg at [10.0, 20.0, 30.0] mm (mass overridden: "
        "True, centre of mass overridden: True)"
    )
    assert cleared["message"] == (
        "Overrides cleared: 0.024 kg at [20.0, 15.0, 10.0] mm, from the geometry"
    )
    assert nothing["status"] == "error" and nothing["error_type"] == "invalid_input"
    assert "clear removes both" in mixed["message"]
