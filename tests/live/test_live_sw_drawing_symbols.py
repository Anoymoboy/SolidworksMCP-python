r"""Weld symbols, datum targets and layers (add-drawing-symbols-layers), on real SolidWorks.

A 60 x 40 x 10 mm plate (Front Plane rectangle extruded 10 mm) is saved and
drawn front-on at 1:1. The tools go through MCP as an agent would call them,
with model points on the view's edges:

- a fillet weld 5 x 50 on both sides of the top edge, field weld and all
  around: each side's texts read back as given; a square-groove weld on the
  arrow side only, no flags; a point on no edge is refused;
- datum target A1 on the bottom edge: the view's count goes to 1;
- a hidden red layer "Welds" made current reads back red, hidden and
  current; a second "Welds" is refused; the layer list shows it.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_drawing_symbols.py::test_welds_targets_and_layers

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_drawing_views import _tools
from tests.live.test_live_sw_static_simulation import _part_template


async def _call(tool: Any, args: dict[str, Any] | None, label: str) -> dict[str, Any]:
    result = await (tool() if args is None else tool(args))
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_welds_targets_and_layers(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    path = str(tmp_path / "weld_plate.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    assert (await adapter.create_drawing()).is_success
    placed = await adapter.create_drawing_view(
        {
            "model_path": path,
            "orientation": "front",
            "position_x": 150,
            "position_y": 150,
        }
    )
    assert placed.is_success, placed.error
    assert (await adapter.set_sheet_scale(1, 1)).is_success
    view = str(placed.data["name"])

    both = await _call(
        tools["add_weld_symbol"],
        {
            "view": view,
            "edge_point_mm": [30, 40, 10],
            "symbol": "fillet",
            "size": 5,
            "length": 50,
            "side": "both",
            "field_weld": True,
            "all_around": True,
        },
        "fillet weld both sides",
    )
    arrow = await _call(
        tools["add_weld_symbol"],
        {"view": view, "edge_point_mm": [60, 20, 10], "symbol": "square", "size": "3"},
        "square weld arrow side",
    )
    off = await _call(
        tools["add_weld_symbol"],
        {"view": view, "edge_point_mm": [30, 20, 10], "symbol": "fillet"},
        "weld off any edge (refused)",
    )
    target = await _call(
        tools["add_datum_target"],
        {"view": view, "point_mm": [30, 0, 10], "label": "A1"},
        "datum target A1",
    )
    layer = await _call(
        tools["add_drawing_layer"],
        {
            "name": "Welds",
            "description": "weld notes",
            "color": [255, 0, 0],
            "visible": False,
            "current": True,
        },
        "layer",
    )
    dup = await _call(
        tools["add_drawing_layer"], {"name": "Welds"}, "layer again (refused)"
    )
    listed = await _call(tools["list_drawing_layers"], None, "layers")

    fillet = {"size": "5", "symbol": "fillet", "length": "50"}
    assert both["status"] == "success", both
    assert both["data"]["sides"] == {"other": fillet, "arrow": fillet}
    assert both["data"]["field_weld"] and both["data"]["all_around"]
    assert arrow["data"]["sides"] == {
        "arrow": {"size": "3", "symbol": "square", "length": ""}
    }
    assert not arrow["data"]["field_weld"] and arrow["data"]["weld_symbols"] == 2
    assert off["status"] == "error"
    assert target["status"] == "success" and target["data"]["datum_targets"] == 1
    assert layer["data"]["color"] == [255, 0, 0]
    assert layer["data"]["visible"] is False and layer["data"]["current"] is True
    assert dup["status"] == "error" and dup["error_type"] == "invalid_input"
    assert [x["name"] for x in listed["data"]["layers"]] == ["Welds"]
