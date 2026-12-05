r"""Sketch fillet, chamfer and split (add-sketch-corners), on real SolidWorks.

A 60 x 40 mm profile of four lines on the Front Plane is drawn with the
adapter's own tools; the edits go through the MCP tools as an agent would
call them, each result is read back from the sketch, and the profile is
extruded 10 mm and its volume checked (0.1 %):

- a fillet of radius 10 at the (60, 40) corner: the right and top lines lose
  10 mm each and a 15.71 mm arc is added; volume
  24 000 - (100 - 25 pi) 10 = 23 785.4 mm³;
- a chamfer at that corner, 20 mm down the right line (`entity`) and 10 mm
  along the top (`distance2_mm`): the lines are 20 and 50 mm; volume
  24 000 - 1000 = 23 000 mm³; a chamfer at a corner the lines don't share
  is refused;
- a split: a 60 mm line split at its middle reads back as two 30 mm lines,
  the first keeping its ID; a point off the line is refused.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_sketch_corners.py::test_a_filleted_corner

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_sketch_edits import _call, _lengths, _line, _tools, _volume
from tests.live.test_live_sw_static_simulation import _part_template


async def _profile(adapter: Any) -> list[str]:
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    return [
        await _line(adapter, *ends)
        for ends in ((0, 0, 60, 0), (60, 0, 60, 40), (60, 40, 0, 40), (0, 40, 0, 0))
    ]


async def _extrude(adapter: Any) -> None:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=10))
    assert made.is_success, made.error


@pytest.mark.asyncio
async def test_a_filleted_corner(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    _bottom, right, top, _left = await _profile(adapter)

    fillet = await _call(
        tools["sketch_fillet"],
        {"entity": right, "other": top, "radius_mm": 10},
        "sketch_fillet R10 at (60, 40)",
    )

    assert fillet["status"] == "success", fillet
    lengths = _lengths(fillet)
    arc = fillet["data"]["added"][0]
    assert lengths[right] == pytest.approx(30.0) and lengths[top] == pytest.approx(50.0)
    assert lengths[arc] == pytest.approx(5 * math.pi, abs=0.01)
    await _extrude(adapter)
    await _volume(
        adapter, "filleted profile extruded 10 mm", 24000 - (100 - 25 * math.pi) * 10
    )


@pytest.mark.asyncio
async def test_a_chamfered_corner(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    bottom, right, top, left = await _profile(adapter)

    apart = await _call(
        tools["sketch_chamfer"],
        {"entity": bottom, "other": top, "distance_mm": 5},
        "sketch_chamfer on lines with no shared corner",
    )
    chamfer = await _call(
        tools["sketch_chamfer"],
        {"entity": right, "other": top, "distance_mm": 20, "distance2_mm": 10},
        "sketch_chamfer 20 mm down the right, 10 mm along the top",
    )

    assert apart["status"] == "error", apart
    assert chamfer["status"] == "success", chamfer
    lengths = _lengths(chamfer)
    evidence("right and top lengths (hand: 20, 50 mm)", [lengths[right], lengths[top]])
    assert lengths[right] == pytest.approx(20.0) and lengths[top] == pytest.approx(50.0)
    assert lengths[left] == pytest.approx(40.0)
    await _extrude(adapter)
    await _volume(adapter, "chamfered profile extruded 10 mm", 23000)


@pytest.mark.asyncio
async def test_a_split_line(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    line = await _line(adapter, 0, 0, 60, 0)

    split = await _call(
        tools["sketch_split"],
        {"entity": line, "point_mm": [30, 0]},
        "sketch_split at 30",
    )
    off = await _call(
        tools["sketch_split"],
        {"entity": line, "point_mm": [10, 20]},
        "sketch_split off the line",
    )

    assert split["status"] == "success", split
    lengths = _lengths(split)
    assert sorted(lengths.values()) == [pytest.approx(30.0), pytest.approx(30.0)]
    assert line in lengths and len(split["data"]["added"]) == 1
    assert off["status"] == "error" and off["error_type"] == "operation_failed", off
