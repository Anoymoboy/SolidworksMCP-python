"""Sketch trim, extend and convert entities (add-sketch-edits), on real SolidWorks.

Sketches go on the Top Plane (sketch coordinates differ from model ones);
lines are drawn with the adapter's own tools and the edits go through the MCP
tools as an agent would call them. Each result is read back from the sketch,
and closed profiles are extruded and their volume checked (0.1 %):

- a cross: the horizontal line trimmed at (45, 10) runs 0 to 30 (30 mm) and
  keeps its ID; the vertical one keeps its ID and 40 mm; an unknown ID is
  refused;
- a corner: a rectangle whose bottom and right lines stop short is closed by
  a corner trim (60 and 40 mm) and extruded 10 mm: 24 000 mm³;
- an extend: a 40 mm line runs on to a wall at x = 60 (60 mm);
- a face outline: a sketch on the Front Plane converts the 60 x 40 x 10 mm
  block's back face (four lines) and extrudes it 5 mm the other way:
  24 000 + 12 000 = 36 000 mm³.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_sketch_edits.py::test_a_trimmed_cross

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.sketching import register_sketching_tools

    mcp = FastMCP("sketch-edits-live")
    await register_sketching_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _line(adapter: Any, *ends: float) -> str:
    result = await adapter.add_line(*ends)
    assert result.is_success, result.error
    return str(result.data)


def _lengths(result: dict[str, Any]) -> dict[str, float]:
    return {s["id"]: s["length_mm"] for s in result["data"]["segments"]}


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


async def _volume(adapter: Any, label: str, hand: float) -> None:
    result = await adapter.get_body_mass_properties()
    assert result.is_success, result.error
    volume = sum(b.get("volume_mm3") or 0 for b in result.data["bodies"])
    evidence(label, {"volume_mm3": round(volume, 2), "hand_mm3": hand})
    assert volume == pytest.approx(hand, rel=0.001)


@pytest.mark.asyncio
async def test_a_trimmed_cross(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Top")).is_success
    h = await _line(adapter, 0, 10, 60, 10)
    v = await _line(adapter, 30, -10, 30, 30)

    trimmed = await _call(
        tools["sketch_trim"],
        {"entity": h, "point_mm": [45, 10]},
        "sketch_trim the cross",
    )
    assert trimmed["status"] == "success", trimmed
    assert _lengths(trimmed) == {h: pytest.approx(30.0), v: pytest.approx(40.0)}

    unknown = await _call(
        tools["sketch_trim"], {"entity": "Line_99", "point_mm": [0, 0]}, "unknown ID"
    )
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"


@pytest.mark.asyncio
async def test_a_closed_corner(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Top")).is_success
    bottom = await _line(adapter, 0, 0, 50, 0)
    right = await _line(adapter, 60, 5, 60, 40)
    await _line(adapter, 60, 40, 0, 40)
    await _line(adapter, 0, 40, 0, 0)

    joined = await _call(
        tools["sketch_trim"],
        {"entity": bottom, "point_mm": [55, 2], "mode": "corner", "other": right},
        "sketch_trim corner",
    )
    assert joined["status"] == "success", joined
    lengths = _lengths(joined)
    assert lengths[bottom] == pytest.approx(60.0) and lengths[right] == pytest.approx(
        40.0
    )
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=10))
    assert made.is_success, made.error
    await _volume(adapter, "the closed rectangle extruded 10 mm", 24000.0)


@pytest.mark.asyncio
async def test_an_extend_and_a_face_outline(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Top")).is_success
    await _line(adapter, 60, -10, 60, 30)
    short = await _line(adapter, 0, 10, 40, 10)
    extended = await _call(
        tools["sketch_extend"], {"entity": short, "point_mm": [38, 10]}, "sketch_extend"
    )
    assert extended["status"] == "success", extended
    assert _lengths(extended)[short] == pytest.approx(60.0)
    assert (await adapter.exit_sketch()).is_success

    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.create_sketch("Front")).is_success
    converted = await _call(
        tools["sketch_convert_entities"],
        {"face_point_mm": [30, 20, 0]},
        "sketch_convert_entities of the back face",
    )
    assert converted["status"] == "success", converted
    assert sorted(_lengths(converted).values()) == [
        pytest.approx(40.0),
        pytest.approx(40.0),
        pytest.approx(60.0),
        pytest.approx(60.0),
    ]
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(
        ExtrusionParameters(depth=5, reverse_direction=True)
    )
    assert made.is_success, made.error
    await _volume(adapter, "the block plus the converted outline 5 mm", 36000.0)
