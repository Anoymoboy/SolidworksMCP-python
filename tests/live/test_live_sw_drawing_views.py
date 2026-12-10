"""Section, detail and projected views (add-drawing-details, phase A), on real SolidWorks.

A 60 x 40 mm rectangle on the Front Plane extruded 10 mm, with a 10 mm hole
cut through its centre (30, 20), is built with the adapter's own tools and
saved; a new drawing at 1:1 gets a front view of it. The views go through
the MCP tools as an agent would call them, with model points in mm, and each
is read back. A view's outline carries a margin of about 4.3 mm on each
side, so sizes are compared less that margin:

- a section through the hole: type ``section``, parent the front view, the
  cut face 10 mm wide and 40 mm tall (0.5 mm); an unknown parent is refused
  with the sheet unchanged;
- a detail at 2:1 around the hole, a projected view right of the front
  (10 x 40 mm) and one below it (60 x 10 mm), each placed by default;
  ``analyze_drawing_views`` lists all four with their types and parents, and
  no two overlap.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_drawing_views.py::test_a_section_through_the_hole

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template

MARGIN_MM = 4.3


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.drawing import register_drawing_tools
    from solidworks_mcp.tools.drawing_analysis import register_drawing_analysis_tools

    mcp = FastMCP("drawing-views-live")
    await register_drawing_tools(mcp, adapter, {})
    await register_drawing_analysis_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _plate_drawing(scratch: Any, tmp_path: Any) -> str:
    """The plate with its hole, saved; a 1:1 drawing with its front view."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_circle(30, 20, 5)).is_success
    assert (await adapter.exit_sketch()).is_success
    cut = await adapter.create_cut_extrude(
        ExtrusionParameters(depth=10, end_condition="ThroughAllBoth")
    )
    assert cut.is_success, cut.error
    path = str(tmp_path / "views_plate.SLDPRT")
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    assert (await adapter.create_drawing()).is_success
    placed = await adapter.create_drawing_view(
        {
            "model_path": path,
            "orientation": "front",
            "position_x": 120,
            "position_y": 160,
        }
    )
    assert placed.is_success, placed.error
    # A new drawing is 2:1 and the view takes the sheet's scale: set it after.
    assert (await adapter.set_sheet_scale(1, 1)).is_success
    return str(placed.data["name"])


def _size(view: dict[str, Any]) -> list[float]:
    """The view's outline less its margin, sheet mm."""
    x0, y0, x1, y1 = view["outline_mm"]
    return [round(x1 - x0 - 2 * MARGIN_MM, 2), round(y1 - y0 - 2 * MARGIN_MM, 2)]


def _overlap(a: list[float], b: list[float]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _edges(adapter: Any, name: str) -> int:
    """How many model edges a view shows."""
    from solidworks_mcp.adapters.solidworks import drawing_views as dv
    from solidworks_mcp.adapters.solidworks.io import _sw_type_info

    found = _sw_type_info.flagged(dv.view(adapter, name), "IView")
    return int(found.GetVisibleEntityCount2(dv._null(), 1))


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_a_section_through_the_hole(scratch, tmp_path):
    tools = await _tools(scratch.adapter)
    front = await _plate_drawing(scratch, tmp_path)

    section = await _call(
        tools["create_section_view"],
        {"view": front, "through_mm": [30, 20, 5]},
        "create_section_view through the hole",
    )
    assert section["status"] == "success", section
    data = section["data"]
    assert data["type"] == "section" and data["parent"] == front
    assert data["scale"] == "1:1"
    size = _size(data)
    evidence("section size less margin (hand: 10 x 40 mm)", size)
    assert size == [pytest.approx(10.0, abs=0.5), pytest.approx(40.0, abs=0.5)]

    unknown = await _call(
        tools["create_section_view"],
        {"view": "No Such View", "through_mm": [30, 20, 5]},
        "create_section_view on an unknown view",
    )
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
    listed = await _call(tools["analyze_drawing_views"], {}, "analyze_drawing_views")
    assert listed["data"]["count"] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("scale", [(1, 1), (2, 3)], ids=["1to1", "2to3"])
async def test_a_section_cuts_where_it_is_asked(scratch, tmp_path, scale):
    """The cut lands on the model point at any view scale.

    The line used to be sketched in sheet mm, which the view's sketch reads
    about its own origin and at its scale: it missed the part, and a missed
    cut still shows the plate's side (a robot-arm build at 2:3). Through
    the hole a section shows the hole's edges; through solid plate it shows
    a plain rectangle.
    """
    adapter = scratch.adapter
    tools = await _tools(adapter)
    front = await _plate_drawing(scratch, tmp_path)
    assert (await adapter.set_sheet_scale(*scale)).is_success

    hole = await _call(
        tools["create_section_view"],
        {"view": front, "through_mm": [30, 20, 5], "position_mm": [240, 160]},
        "section through the hole",
    )
    solid = await _call(
        tools["create_section_view"],
        {"view": front, "through_mm": [10, 20, 5], "position_mm": [240, 60]},
        "section through solid plate",
    )
    assert hole["status"] == "success" and solid["status"] == "success"
    counts = [
        _edges(adapter, hole["data"]["name"]),
        _edges(adapter, solid["data"]["name"]),
    ]
    evidence("edges shown: through the hole, through solid (probe: 10, 4)", counts)
    assert counts[0] > counts[1] == 4


@pytest.mark.asyncio
async def test_a_detail_and_projections(scratch, tmp_path):
    tools = await _tools(scratch.adapter)
    front = await _plate_drawing(scratch, tmp_path)

    detail = await _call(
        tools["create_detail_view"],
        {"view": front, "center_mm": [30, 20, 10], "radius_mm": 8, "scale": "2:1"},
        "create_detail_view around the hole",
    )
    assert detail["status"] == "success", detail
    assert detail["data"]["type"] == "detail" and detail["data"]["scale"] == "2:1"
    assert detail["data"]["parent"] == front
    # Around the hole the detail shows its circle; misplaced, it showed none.
    shown = _edges(scratch.adapter, detail["data"]["name"])
    evidence("edges the detail view shows", shown)
    assert shown >= 1

    right = await _call(
        tools["create_projected_view"],
        {"view": front, "side": "right"},
        "create_projected_view right",
    )
    assert right["status"] == "success", right
    assert right["data"]["type"] == "projected" and right["data"]["parent"] == front
    right_size = _size(right["data"])
    evidence("right view less margin (hand: 10 x 40 mm)", right_size)
    assert right_size == [pytest.approx(10.0, abs=0.5), pytest.approx(40.0, abs=0.5)]

    below = await _call(
        tools["create_projected_view"],
        {"view": front, "side": "below"},
        "create_projected_view below",
    )
    assert below["status"] == "success", below
    below_size = _size(below["data"])
    evidence("view below less margin (hand: 60 x 10 mm)", below_size)
    assert below_size == [pytest.approx(60.0, abs=0.5), pytest.approx(10.0, abs=0.5)]

    listed = await _call(tools["analyze_drawing_views"], {}, "analyze_drawing_views")
    views = listed["data"]["views"]
    assert [v["type"] for v in views] == ["model", "detail", "projected", "projected"]
    assert all(v["parent"] == front for v in views[1:])
    overlaps = [
        (a["name"], b["name"])
        for i, a in enumerate(views)
        for b in views[i + 1 :]
        if _overlap(a["outline_mm"], b["outline_mm"])
    ]
    evidence("views placed by default that overlap (none expected)", overlaps)
    assert overlaps == []
