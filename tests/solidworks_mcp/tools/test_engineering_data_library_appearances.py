"""The library appearance tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.engineering_data import register_engineering_data_tools


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_engineering_data_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    found = await tools["find_appearances"]()
    applied = await tools["apply_appearance"](
        {"appearance": "oak", "scope": "face", "point_mm": [20, 15, 20]}
    )
    listed = await tools["list_appearances"]()
    removed = await tools["remove_appearance"]({"appearance": "oak"})
    nothing = await tools["remove_appearance"]()
    wrong = await tools["apply_appearance"](
        {"appearance": "oak", "point_mm": [1, 2, 3]}
    )
    unknown = await tools["apply_appearance"]({"appearance": "pine"})

    assert found["message"] == "Found 4 of 4 appearances"
    assert applied["message"] == "Applied oak to the face"
    assert listed["message"] == "The part carries 1 appearance(s)"
    assert removed["message"] == "Removed oak"
    assert nothing["message"] == "The part had no appearance"
    assert wrong["error_type"] == "invalid_input"
    assert unknown["error_type"] == "not_found"
