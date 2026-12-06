r"""Move, align and scale drawing views (add-view-layout), on real SolidWorks.

A 60 x 40 x 10 mm plate is built and saved; a 1:1 drawing gets a front view
at (120, 150) mm and projected views to its right and below. The tools go
through MCP as an agent would call them, each reply read back from the
sheet:

- moving the front view to (100, 160) carries both projections with it (the
  right view to (175, 160));
- moving the right view to (230, 100) keeps it in line with the front view
  (y stays 160, `held_by_alignment` names y); with `break_alignment` it goes
  to (230, 100);
- aligning it horizontally with the front view brings it back to y 160;
  aligning a view with itself is refused;
- the view below at 2:1 reads 2:1 and its outline doubles; "sheet" puts it
  back to 1:1.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_view_layout.py::test_layout_of_the_plate

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call, _tools


def _width(data: dict) -> float:
    out = data["outline_mm"]
    return out[2] - out[0]


@pytest.mark.asyncio
async def test_layout_of_the_plate(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    path = str(tmp_path / "layout_plate.SLDPRT")
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    assert (await adapter.create_drawing()).is_success
    placed = await adapter.create_drawing_view(
        {
            "model_path": path,
            "orientation": "front",
            "position_x": 120,
            "position_y": 150,
        }
    )
    assert placed.is_success, placed.error
    assert (await adapter.set_sheet_scale(1, 1)).is_success
    front = str(placed.data["name"])
    right = (await adapter.create_projected_view(front, "right")).data["name"]
    below = (await adapter.create_projected_view(front, "below")).data["name"]

    moved = await _call(
        tools["move_drawing_view"],
        {"view": front, "position_mm": [100, 160]},
        "move_drawing_view front to (100, 160)",
    )
    held = await _call(
        tools["move_drawing_view"],
        {"view": right, "position_mm": [230, 100]},
        "move_drawing_view right to (230, 100), aligned",
    )
    freed = await _call(
        tools["move_drawing_view"],
        {"view": right, "position_mm": [230, 100], "break_alignment": True},
        "move_drawing_view right to (230, 100), break_alignment",
    )
    aligned = await _call(
        tools["align_drawing_view"],
        {"view": right, "to_view": front, "direction": "horizontal"},
        "align_drawing_view right horizontal with front",
    )
    itself = await _call(
        tools["align_drawing_view"],
        {"view": right, "to_view": right},
        "align_drawing_view with itself",
    )
    before = await _call(
        tools["set_view_scale"], {"view": below, "scale": "sheet"}, "below on sheet"
    )
    doubled = await _call(
        tools["set_view_scale"], {"view": below, "scale": "2:1"}, "below at 2:1"
    )
    back = await _call(
        tools["set_view_scale"], {"view": below, "scale": "sheet"}, "below back"
    )

    assert moved["status"] == "success", moved
    assert moved["data"]["position_mm"] == pytest.approx([100.0, 160.0], abs=0.05)
    assert moved["data"]["views"][right] == pytest.approx([175.0, 160.0], abs=0.05)
    assert held["data"]["position_mm"] == pytest.approx([230.0, 160.0], abs=0.05)
    assert held["data"]["held_by_alignment"] == ["y"]
    assert freed["data"]["position_mm"] == pytest.approx([230.0, 100.0], abs=0.05)
    assert freed["data"]["alignment"] == "free"
    assert aligned["status"] == "success", aligned
    assert aligned["data"]["position_mm"][1] == pytest.approx(160.0, abs=0.05)
    assert itself["status"] == "error" and itself["error_type"] == "invalid_input"
    assert doubled["data"]["scale"] == "2:1"
    assert doubled["data"]["uses_sheet_scale"] is False
    assert _width(doubled["data"]) > 1.9 * (_width(before["data"]) - 8.6)
    assert back["data"]["scale"] == "1:1" and back["data"]["uses_sheet_scale"] is True
