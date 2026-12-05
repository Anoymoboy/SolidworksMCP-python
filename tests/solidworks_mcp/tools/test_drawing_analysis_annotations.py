"""analyze_drawing_annotations on the mock adapter (add-drawing-details)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing_analysis import register_drawing_analysis_tools


@pytest.mark.asyncio
async def test_annotations_are_listed(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_drawing_analysis_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_drawing()
    await mock_adapter.add_note({"text": "BREAK SHARP EDGES"})

    result = await tools["analyze_drawing_annotations"]()

    assert result["message"] == "1 annotations (note 1); 0 dangling"
    assert result["data"]["annotations"][0]["text"] == "BREAK SHARP EDGES"


@pytest.mark.asyncio
async def test_annotations_need_the_capability(mcp_server, mock_config) -> None:  # noqa: ANN001
    await register_drawing_analysis_tools(mcp_server, object(), mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}

    result = await tools["analyze_drawing_annotations"]({})

    assert "does not support analyze_drawing_annotations" in result["message"]
