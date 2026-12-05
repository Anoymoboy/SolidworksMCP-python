"""The sketch trim, extend and convert tools on the mock adapter (add-sketch-edits)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.sketching import (
    SketchConvertEntitiesInput,
    SketchExtendInput,
    SketchTrimInput,
    register_sketching_tools,
)


def test_inputs_validate() -> None:
    trim = SketchTrimInput(
        entity=" Line_1 ", point_mm=[1, 2], mode="Corner", other="Line_2"
    )
    assert (trim.entity, trim.mode, trim.other) == ("Line_1", "corner", "Line_2")
    assert SketchExtendInput(entity="L", point_mm=[1, 2]).point_mm == [1.0, 2.0]
    assert SketchConvertEntitiesInput(face_point_mm=[1, 2, 3]).edge_points_mm is None
    for model, kwargs in (
        (SketchTrimInput, {"entity": "L", "point_mm": [1, 2], "other": "M"}),
        (SketchTrimInput, {"entity": "L", "point_mm": [1, 2], "mode": "corner"}),
        (SketchExtendInput, {"entity": "", "point_mm": [1, 2]}),
        (SketchConvertEntitiesInput, {}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_sketching_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Top")
    h = (await mock_adapter.add_line(0, 0, 60, 0)).data
    v = (await mock_adapter.add_line(30, -20, 30, 20)).data

    trimmed = await tools["sketch_trim"]({"entity": h, "point_mm": [45, 0]})
    deleted = await tools["sketch_trim"]({"entity": h, "point_mm": [10, 0]})
    extended = await tools["sketch_extend"]({"entity": v, "point_mm": [30, 19]})
    wall = (await mock_adapter.add_line(0, 50, 60, 50)).data
    reached = await tools["sketch_extend"]({"entity": v, "point_mm": [30, 19]})
    converted = await tools["sketch_convert_entities"]({"face_point_mm": [30, 20, 0]})
    unknown = await tools["sketch_trim"]({"entity": "Nope", "point_mm": [0, 0]})

    assert trimmed["message"] == f"Trimmed {h} (closest): {h} 30.0 mm, {v} 40.0 mm"
    assert deleted["message"].endswith(f"removed {h}")
    assert extended["error_type"] == "operation_failed"
    assert (
        reached["message"].startswith(f"Extended {v}:") and wall in reached["message"]
    )
    assert "added" in converted["message"]
    assert unknown["error_type"] == "not_found"


@pytest.mark.asyncio
async def test_convert_needs_the_capability(mcp_server, mock_config) -> None:  # noqa: ANN001
    await register_sketching_tools(mcp_server, object(), mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}

    result = await tools["sketch_convert_entities"]({"face_point_mm": [0, 0, 0]})
    trim = await tools["sketch_trim"]({"entity": "L", "point_mm": [0, 0]})
    extend = await tools["sketch_extend"]({"entity": "L", "point_mm": [0, 0]})

    assert "does not support sketch_convert_entities" in result["message"]
    assert "does not support sketch_trim" in trim["message"]
    assert "does not support sketch_extend" in extend["message"]
