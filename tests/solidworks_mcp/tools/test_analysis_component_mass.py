"""The component mass tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.analysis import register_analysis_tools


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_analysis_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    await mock_adapter.insert_component("block.sldprt")

    every = await tools["get_component_mass_properties"]()
    one = await tools["get_component_mass_properties"]({"components": ["component-1"]})
    unknown = await tools["get_component_mass_properties"]({"components": ["x-9"]})

    assert every["message"] == "1 component(s): component-1 24.0 g; assembly 24.0 g"
    assert one["data"]["count"] == 1
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
