"""The sheet setup and title block tools on the mock adapter (add-drawing-details)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import (
    UpdateSheetFormatInput,
    UpdateTitleBlockInput,
    register_drawing_tools,
)


def test_inputs_validate() -> None:
    assert UpdateSheetFormatInput(paper_size="A3", scale="1:2").paper_size == "A3"
    titled = UpdateTitleBlockInput(title="Plate", drawing_path="x.slddrw")
    assert titled.fields() == {"title": "Plate"}
    for model, kwargs in (
        (UpdateSheetFormatInput, {}),
        (UpdateSheetFormatInput, {"paper_size": "custom", "width_mm": 500}),
        (UpdateTitleBlockInput, {}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_drawing_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_drawing()
    await mock_adapter.create_drawing_view(
        {"model_path": "plate.SLDPRT", "orientation": "front"}
    )

    sheet = await tools["update_sheet_format"](
        {"paper_size": "A3", "scale": "1:2", "projection": "first"}
    )
    titled = await tools["update_title_block"](
        {"title": "Plate", "drawing_number": "D-1"}
    )
    shown = await tools["update_title_block"]({"drawn_by": "MS"})
    bad = await tools["update_sheet_format"]({"paper_size": "A9"})
    missing = await tools["update_sheet_format"]({"format_file": "nope.drt"})

    assert sheet["message"] == "Sheet A3 (420.0 x 297.0 mm), scale 1:2, first angle"
    assert titled["message"] == (
        "Title block: title 'Plate', drawing_number 'D-1'; not shown on this sheet: "
        "drawing_number"
    )
    assert shown["message"] == "Title block: drawn_by 'MS'"
    assert bad["error_type"] == "invalid_input"
    assert missing["error_type"] == "invalid_input"
