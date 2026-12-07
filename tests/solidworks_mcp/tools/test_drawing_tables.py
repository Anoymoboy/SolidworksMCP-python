"""The sheet order and general table tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import (
    AddGeneralTableInput,
    RenameSheetInput,
    register_drawing_tools,
)


def test_inputs_validate() -> None:
    assert RenameSheetInput(name=" Sheet1 ", new_name=" Front ").new_name == "Front"
    for model, kwargs in (
        (RenameSheetInput, {"name": "Sheet1", "new_name": " "}),
        (AddGeneralTableInput, {"rows": [["a"], ["b", "c"]], "position_mm": [0, 0]}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_drawing_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_drawing()
    await mock_adapter.add_sheet()

    renamed = await tools["rename_sheet"]({"name": "Sheet2", "new_name": "Details"})
    order = await tools["reorder_sheets"]({"order": ["Details", "Sheet1"]})
    table = await tools["add_general_table"](
        {"rows": [["Item", "Qty"], ["Bolt", 4]], "position_mm": [30, 250]}
    )

    assert renamed["message"].startswith("Renamed Sheet2 to Details; sheets: ")
    assert order["message"].startswith("Sheets now: Details")
    assert table["message"] == "Added a 2 x 2 table at [30.0, 250.0] mm"
