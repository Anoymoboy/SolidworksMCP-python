r"""Break views, cropped views and centerlines (add-drawing-breaks-crops), on real SolidWorks.

A 200 x 20 x 10 mm bar and an r 10 mm, 100 mm shaft (revolved about x) are
built with the adapter's own tools and saved; a drawing gets two front views
of the bar and one of the shaft, then the sheet goes to 1:2. The tools go
through MCP as an agent would call them:

- breaking the first bar view between model x 50 and 150 mm takes 100 mm of
  model out: 50 mm of sheet at 1:2, so the view is 40 mm narrower (less the
  10 mm break gap); two points at the same x are refused;
- cropping the second bar view to a 15 mm circle reads back cropped (7.5 mm
  on the sheet); a second crop is refused;
- the shaft view gets one centerline (its axis); the bar seen face-on gets
  none and is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_drawing_breaks.py::test_break_crop_and_centerlines

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_drawing_views import _tools
from tests.live.test_live_sw_static_simulation import _part_template


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_break_crop_and_centerlines(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters, RevolveParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    bar = str(tmp_path / "break_bar.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 200, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.save_file(bar)).is_success
    scratch.written_files.append(bar)
    shaft = str(tmp_path / "centre_shaft.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_centerline(-10, 0, 110, 0)).is_success
    assert (await adapter.add_rectangle(0, 0, 100, 10)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_revolve(RevolveParameters(angle=360))).is_success
    assert (await adapter.save_file(shaft)).is_success
    scratch.written_files.append(shaft)
    assert (await adapter.create_drawing()).is_success
    names = []
    for path, y in ((bar, 220), (bar, 150), (shaft, 80)):
        placed = await adapter.create_drawing_view(
            {
                "model_path": path,
                "orientation": "front",
                "position_x": 150,
                "position_y": y,
            }
        )
        assert placed.is_success, placed.error
        names.append(str(placed.data["name"]))
    assert (await adapter.set_sheet_scale(1, 2)).is_success
    first, second, third = names

    same = await _call(
        tools["create_break_view"],
        {"view": first, "from_mm": [50, 10, 10], "to_mm": [50, 0, 10]},
        "break at one x (refused)",
    )
    broke = await _call(
        tools["create_break_view"],
        {"view": first, "from_mm": [50, 10, 10], "to_mm": [150, 10, 10]},
        "break x 50-150",
    )
    cropped = await _call(
        tools["crop_view"],
        {"view": second, "center_mm": [20, 10, 10], "radius_mm": 15},
        "crop",
    )
    again = await _call(
        tools["crop_view"],
        {"view": second, "center_mm": [20, 10, 10], "radius_mm": 15},
        "crop again (refused)",
    )
    lines = await _call(tools["add_centerlines"], {"view": third}, "shaft centerline")
    none = await _call(
        tools["add_centerlines"], {"view": first}, "bar centerline (refused)"
    )

    assert same["status"] == "error" and same["error_type"] == "invalid_input"
    assert broke["status"] == "success", broke
    assert broke["data"]["removed_mm"] == pytest.approx(100.0)
    assert broke["data"]["shortened_mm"] == pytest.approx(40.0, abs=0.5)
    assert cropped["status"] == "success", cropped
    assert cropped["data"]["radius_sheet_mm"] == pytest.approx(7.5)
    assert again["status"] == "error" and again["error_type"] == "invalid_input"
    assert lines["status"] == "success", lines
    assert lines["data"]["added"] == 1
    assert none["status"] == "error" and none["error_type"] == "invalid_input"
