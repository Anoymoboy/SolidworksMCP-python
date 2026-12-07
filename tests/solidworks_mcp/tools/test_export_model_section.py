"""The section cut tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.export import register_export_tools


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    shown = await tools["set_model_section"]({"plane": "Front", "offset_mm": 5})
    flipped = await tools["set_model_section"]({"plane": "Top", "reverse": True})
    cleared = await tools["clear_model_section"]()
    nothing = await tools["clear_model_section"]()
    unknown = await tools["set_model_section"]({"plane": "Plane9"})

    assert shown["message"] == "The view is cut at 5.0 mm from Front Plane"
    assert flipped["message"].endswith("(the other side kept)")
    assert cleared["message"] == "Took the section on Top Plane off"
    assert nothing["message"] == "No section was shown"
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
