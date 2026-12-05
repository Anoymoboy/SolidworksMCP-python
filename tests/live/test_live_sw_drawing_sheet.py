"""Sheet setup, the title block and the annotations (add-drawing-details, phase C), on real SolidWorks.

The 60 x 40 x 10 mm plate with a 10 mm hole and its 1:1 drawing with a front
view are built as in ``test_live_sw_drawing_views.py``. The tools go through
MCP as an agent would call them, and everything is read back:

- an A3 sheet at 1:2, first angle: the sheet reads 420 x 297 mm, 1:2, first;
  the front view follows to 1:2; the title block shows the title (the
  part's Description), drawn by and revision, and says the drawing number is
  shown nowhere on this format;
- a 500 x 300 mm custom sheet (no format) read back, an unknown paper size
  refused; a note, a dimension and center marks listed by
  ``analyze_drawing_annotations``, with no sheet format items.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_drawing_sheet.py::test_an_a3_sheet_and_title_block

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_drawing_views import _call, _plate_drawing


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.drawing import register_drawing_tools
    from solidworks_mcp.tools.drawing_analysis import register_drawing_analysis_tools

    mcp = FastMCP("drawing-sheet-live")
    await register_drawing_tools(mcp, adapter, {})
    await register_drawing_analysis_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


@pytest.mark.asyncio
async def test_an_a3_sheet_and_title_block(scratch, tmp_path):
    tools = await _tools(scratch.adapter)
    front = await _plate_drawing(scratch, tmp_path)

    sheet = await _call(
        tools["update_sheet_format"],
        {"paper_size": "A3", "scale": "1:2", "projection": "first"},
        "update_sheet_format A3 1:2 first",
    )
    assert sheet["status"] == "success", sheet
    data = sheet["data"]
    assert (data["paper_size"], data["scale"], data["projection"]) == (
        "A3",
        "1:2",
        "first",
    )
    assert [data["width_mm"], data["height_mm"]] == [420.0, 297.0]
    views = await _call(tools["analyze_drawing_views"], {}, "analyze_drawing_views")
    front_view = views["data"]["views"][0]
    evidence("front view after the sheet change", front_view)
    # The views follow the sheet scale. (The outline's margin is not fixed:
    # about 4.3 mm a side at 1:1 and 2:1, 5.9 mm at 1:2, so sizes are not
    # read off the outline here.)
    assert front_view["scale"] == "1:2" and front_view["scale_decimal"] == 0.5

    titled = await _call(
        tools["update_title_block"],
        {
            "title": "Plate",
            "drawn_by": "MS",
            "revision": "A",
            "drawing_number": "D-001",
        },
        "update_title_block",
    )
    assert titled["status"] == "success", titled
    fields = titled["data"]["fields"]
    assert fields["title"]["shown"] == ["Plate"]
    assert fields["drawn_by"]["shown"] == ["MS"]
    assert fields["revision"]["shown"] == ["A"]
    assert titled["data"]["not_shown"] == ["drawing_number"]
    assert front in [v["name"] for v in views["data"]["views"]]


@pytest.mark.asyncio
async def test_custom_sheet_and_annotations(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    front = await _plate_drawing(scratch, tmp_path)

    custom = await _call(
        tools["update_sheet_format"],
        {"paper_size": "custom", "width_mm": 500, "height_mm": 300},
        "update_sheet_format custom 500 x 300",
    )
    assert custom["status"] == "success", custom
    assert [custom["data"]["width_mm"], custom["data"]["height_mm"]] == [500.0, 300.0]
    bad = await _call(
        tools["update_sheet_format"], {"paper_size": "A9"}, "update_sheet_format A9"
    )
    assert bad["status"] == "error" and bad["error_type"] == "invalid_input"

    assert (
        await adapter.add_note(
            {"text": "BREAK SHARP EDGES", "position_x": 60, "position_y": 40}
        )
    ).is_success
    hole = await tools["add_dimension"](
        {"view": front, "kind": "diameter", "points_mm": [[35, 20, 10]]}
    )
    assert hole["status"] == "success", hole
    assert (await adapter.auto_center_marks(front)).is_success

    listed = await _call(
        tools["analyze_drawing_annotations"], {}, "analyze_drawing_annotations"
    )
    assert listed["status"] == "success", listed
    data = listed["data"]
    texts = [a["text"] for a in data["annotations"] if a["type"] == "note"]
    assert "BREAK SHARP EDGES" in texts
    assert data["by_type"].get("dimension") == 1
    assert data["by_type"].get("center_mark", 0) >= 1
    assert data["sheet_format_items"] == 0
