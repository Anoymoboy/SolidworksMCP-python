"""The multi-sheet drawing tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import (
    AddSheetInput,
    SheetNameInput,
    register_drawing_tools,
)


def test_inputs_validate() -> None:
    assert AddSheetInput().name is None
    assert AddSheetInput(name=" Parts ", paper_size="A4", scale="1:2").name == "Parts"
    assert SheetNameInput(name=" Sheet1 ").name == "Sheet1"
    for model, kwargs in (
        (AddSheetInput, {"name": " "}),
        (AddSheetInput, {"paper_size": "custom"}),
        (AddSheetInput, {"scale": "x"}),
        (SheetNameInput, {"name": ""}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_drawing_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_drawing()
    await mock_adapter.create_drawing_view(
        {
            "model_path": "plate.SLDPRT",
            "orientation": "front",
            "position_x": 150,
            "position_y": 150,
        }
    )

    listed = await tools["list_sheets"]()
    added = await tools["add_sheet"](
        {"name": "Parts", "paper_size": "A4", "scale": "1:2"}
    )
    back = await tools["activate_sheet"]({"name": "Sheet1"})
    deleted = await tools["delete_sheet"]({"name": "Parts"})
    only = await tools["delete_sheet"]({"name": "Sheet1"})
    unknown = await tools["activate_sheet"]({"name": "Nope"})

    assert listed["message"] == "1 sheet(s): Sheet1* (A, 2:1, 1 view(s)) (* current)"
    assert added["message"].startswith(
        "Added Parts: Sheet1 (A, 2:1, 1 view(s)), Parts* (A4"
    )
    assert back["message"].startswith("Now on Sheet1: Sheet1*")
    assert deleted["message"].startswith("Deleted Parts and 0 view(s); left: Sheet1*")
    assert only["status"] == "error" and only["error_type"] == "invalid_input"
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
