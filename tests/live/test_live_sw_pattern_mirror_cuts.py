"""Patterns and mirrors of a cut, on real SolidWorks.

A 60 x 60 x 10 mm plate centred on the origin (36 000 mm³) gets a 6 mm hole
cut through it 20 mm right of the centre (one hole: pi x 3² x 10 = 282.74 mm³),
built with the adapter's own tools. The pattern and the mirror go through the
MCP tools, and each volume is checked against a hand value (0.1 %):

- ``pattern_circular`` of the cut, four instances about the z axis: four
  holes, 36 000 - 4 x 282.74 = 34 869.0 mm³, ``change`` ``removed``;
- ``mirror_feature`` of the cut about the Right Plane (a feature mirror):
  two holes, 36 000 - 2 x 282.74 = 35 434.5 mm³, ``change`` ``removed``.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_pattern_mirror_cuts.py::test_a_ring_of_cut_holes

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template

PLATE = 60.0 * 60.0 * 10.0
HOLE = math.pi * 3.0**2 * 10.0


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.modeling import register_modeling_tools

    mcp = FastMCP("pattern-mirror-cuts-live")
    await register_modeling_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _plate_with_a_hole(adapter: Any) -> str:
    """The plate and one cut hole; the cut's feature name."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(-30, -30, 30, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_circle(20, 0, 3)).is_success
    assert (await adapter.exit_sketch()).is_success
    cut = await adapter.create_cut_extrude(
        ExtrusionParameters(depth=10, end_condition="ThroughAllBoth")
    )
    assert cut.is_success, cut.error
    features = await adapter.list_features()
    names = [f.get("name") for f in features.data or [] if isinstance(f, dict)]
    return next(n for n in reversed(names) if n and n.startswith("Cut-Extrude"))


async def _volume(adapter: Any, label: str, hand: float) -> None:
    result = await adapter.get_body_mass_properties()
    assert result.is_success, result.error
    volume = sum(b.get("volume_mm3") or 0 for b in result.data["bodies"])
    evidence(label, {"volume_mm3": round(volume, 2), "hand_mm3": round(hand, 2)})
    assert volume == pytest.approx(hand, rel=0.001)


@pytest.mark.asyncio
async def test_a_ring_of_cut_holes(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    cut = await _plate_with_a_hole(adapter)
    await _volume(adapter, "one hole", PLATE - HOLE)
    axis = await tools["create_axis"]({"reference": "z"})
    assert axis["status"] == "success", axis
    axis_name = axis["axis"].get("name") or "Axis1"

    result = await tools["pattern_circular"](
        {"features": [cut], "axis": axis_name, "count": 4}
    )
    evidence("pattern_circular of the cut", result)
    assert result["status"] == "success", result
    assert result["pattern"]["change"] == "removed"
    await _volume(adapter, "four holes", PLATE - 4 * HOLE)


@pytest.mark.asyncio
async def test_a_mirrored_cut_hole(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    cut = await _plate_with_a_hole(adapter)

    result = await tools["mirror_feature"](
        {"features": [cut], "mirror_plane": "Right Plane", "mirror_bodies": False}
    )
    evidence("mirror_feature of the cut", result)
    assert result["status"] == "success", result
    assert result["mirror"]["change"] == "removed"
    await _volume(adapter, "two holes", PLATE - 2 * HOLE)
