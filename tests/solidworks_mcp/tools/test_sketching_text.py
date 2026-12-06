"""The sketch text tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.sketching import AddSketchTextInput, register_sketching_tools


def test_inputs_validate() -> None:
    made = AddSketchTextInput(text="PN-1", x=1, y=2, height=8, font=" Arial ")
    assert (made.text, made.font, made.height) == ("PN-1", "Arial", 8)
    for kwargs in (
        {"text": "", "x": 0, "y": 0},
        {"text": "A", "x": 0, "y": 0, "height": 0},
        {"text": "A", "x": 0, "y": 0, "font": " "},
    ):
        with pytest.raises(ValueError):
            AddSketchTextInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_sketching_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    closed = await tools["add_sketch_text"]({"text": "AB", "x": 0, "y": 0})
    await mock_adapter.create_sketch("Front")
    made = await tools["add_sketch_text"](
        {"text": "MCP", "x": 10, "y": 15, "height": 8, "font": "Arial"}
    )
    bad = await tools["add_sketch_text"]({"text": "A", "x": 0, "y": 0, "bold": "x"})

    assert closed["status"] == "error"
    assert made["message"] == "Added sketch text 'MCP' 8.0 mm Arial at [10.0, 15.0]"
    assert made["data"]["edge_count"] == 12
    assert bad["status"] == "error" and bad["error_type"] == "invalid_input"
