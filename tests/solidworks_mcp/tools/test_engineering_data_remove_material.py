"""The remove_material tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.engineering_data import register_engineering_data_tools


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_engineering_data_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.set_material("AISI 1020")

    removed = await tools["remove_material"]()
    none = await tools["remove_material"]({"configuration": "Default"})

    assert removed["message"] == "Removed AISI 1020"
    assert none["message"] == "The part had no material; none now"
