"""The drawing completeness check (add-drawing-details, phase D), on real SolidWorks.

The 60 x 40 x 10 mm plate with a 10 mm hole and its 1:1 drawing with a front
view are built as in ``test_live_sw_drawing_views.py``; a right view is
projected and the sheet set to A3 (a standard format with a title block).

``validate_drawing_completeness`` then reports what is missing: both views
without dimensions, the empty title block fields, and the plate's 10 mm depth
(a model dimension) shown nowhere. Each finding is fixed with the tool its
message names (the width and height in the front view, the 10 mm depth in the
right view, the title block filled), and the drawing then reads complete.

Run it with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_drawing_completeness.py::test_a_drawing_made_complete

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_drawing_sheet import _tools
from tests.live.test_live_sw_drawing_views import _call, _plate_drawing


@pytest.mark.asyncio
async def test_a_drawing_made_complete(scratch, tmp_path):
    tools = await _tools(scratch.adapter)
    front = await _plate_drawing(scratch, tmp_path)
    right = await _call(
        tools["create_projected_view"], {"view": front, "side": "right"}, "right view"
    )
    assert right["status"] == "success", right
    right_name = right["data"]["name"]
    sheet = await _call(
        tools["update_sheet_format"], {"paper_size": "A3"}, "an A3 sheet"
    )
    assert sheet["status"] == "success", sheet

    first = await _call(
        tools["validate_drawing_completeness"], {}, "validate before the fixes"
    )
    assert first["status"] == "success", first
    data = first["data"]
    assert data["complete"] is False
    lacking = {
        f.get("view")
        for f in data["findings"]
        if f["code"] == "view_without_dimensions"
    }
    assert lacking == {front, right_name}
    empty = {f["field"] for f in data["findings"] if f["code"] == "empty_title_field"}
    assert {"title", "drawn_by"} <= empty
    hidden = [
        f["dimension"]
        for f in data["findings"]
        if f["code"] == "model_dimension_not_shown"
    ]
    assert "D1@Boss-Extrude1" in hidden

    for args in (
        {"view": front, "kind": "horizontal", "points_mm": [[0, 20, 10], [60, 20, 10]]},
        {"view": front, "kind": "vertical", "points_mm": [[30, 0, 10], [30, 40, 10]]},
        {
            "view": right_name,
            "kind": "horizontal",
            "points_mm": [[60, 20, 0], [60, 20, 10]],
        },
    ):
        dim = await _call(
            tools["add_dimension"], args, f"add_dimension in {args['view']}"
        )
        assert dim["status"] == "success", dim
    titled = await _call(
        tools["update_title_block"],
        {field: f"{field} text" for field in sorted(empty)},
        "update_title_block for the empty fields",
    )
    assert titled["status"] == "success", titled

    second = await _call(
        tools["validate_drawing_completeness"], {}, "validate after the fixes"
    )
    assert second["status"] == "success", second
    assert second["data"]["findings"] == []
    assert second["data"]["complete"] is True
