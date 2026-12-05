"""The revision table tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import AddRevisionInput, register_drawing_tools


def test_inputs_validate() -> None:
    checked = AddRevisionInput(description=" Hole moved ", revision=" B ", approved=" ")
    assert (checked.description, checked.revision, checked.approved) == (
        "Hole moved",
        "B",
        None,
    )
    assert AddRevisionInput(description="X", date="2026-12-05").date == "2026-12-05"
    for kwargs in ({"description": ""}, {"description": "X", "date": "5/12/26"}):
        with pytest.raises(ValueError):
            AddRevisionInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_drawing_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_drawing()

    empty = await tools["list_revisions"]()
    added = await tools["add_revision"]({"description": "Initial release"})
    again = await tools["add_revision"]({"description": "Copy", "revision": "A"})
    listed = await tools["list_revisions"]()

    assert empty["message"] == "0 revision(s): no revisions; current None"
    assert added["message"] == (
        "Added revision A: A Initial release (12/5/2026); current A"
    )
    assert again["status"] == "error" and again["error_type"] == "invalid_input"
    assert listed["data"]["count"] == 1
