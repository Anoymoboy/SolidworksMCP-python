r"""Sketch text (add-sketch-text), on real SolidWorks.

The text goes through the MCP tool as an agent would call it, is read back
from the sketch, and is then extruded:

- raised: "AB" 10 mm Arial on the Front Plane, extruded 2 mm; the letters'
  bounding box is 10 mm tall (0.5 mm) and 2 mm deep; text with no
  characters is refused;
- engraved: "MCP" 8 mm Arial cut 1 mm into a 60 x 40 x 10 mm plate; the
  plate's volume drops below 24 000 mm³ by less than the text's box
  (3 letters x 8 x 8 mm x 1 mm).

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_sketch_text.py::test_raised_letters

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_sketch_edits import _call, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_raised_letters(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters
    from solidworks_mcp.adapters.solidworks import part_features as pf

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success

    empty = await _call(
        tools["add_sketch_text"], {"text": " ", "x": 0, "y": 0}, "add_sketch_text ' '"
    )
    made = await _call(
        tools["add_sketch_text"],
        {"text": "AB", "x": 5, "y": 15, "height": 10, "font": "Arial"},
        "add_sketch_text 'AB' 10 mm Arial at (5, 15)",
    )

    assert empty["status"] == "error" and empty["error_type"] == "invalid_input"
    assert made["status"] == "success", made
    data = made["data"]
    assert data["text"] == "AB" and data["font"] == "Arial"
    assert data["height_mm"] == pytest.approx(10.0)
    assert data["position_mm"] == pytest.approx([5.0, 15.0])
    assert data["edge_count"] > 0
    assert (await adapter.exit_sketch()).is_success
    raised = await adapter.create_extrusion(ExtrusionParameters(depth=2))
    assert raised.is_success, raised.error
    shot = pf.snapshot(adapter)
    evidence("raised letters (hand: about 10 mm tall, 2 mm deep)", shot)
    height, depth = shot["box_size_mm"][1], shot["box_size_mm"][2]
    assert height == pytest.approx(10.0, abs=0.5) and depth == pytest.approx(2.0)


@pytest.mark.asyncio
async def test_engraved_letters(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.create_sketch("Front")).is_success

    made = await _call(
        tools["add_sketch_text"],
        {"text": "MCP", "x": 10, "y": 15, "height": 8, "font": "Arial"},
        "add_sketch_text 'MCP' 8 mm Arial at (10, 15)",
    )

    assert made["status"] == "success", made
    assert made["data"]["height_mm"] == pytest.approx(8.0)
    assert (await adapter.exit_sketch()).is_success
    cut = await adapter.create_cut_extrude(ExtrusionParameters(depth=1))
    assert cut.is_success, cut.error
    result = await adapter.get_body_mass_properties()
    assert result.is_success, result.error
    volume = sum(b.get("volume_mm3") or 0 for b in result.data["bodies"])
    removed = 24000 - volume
    evidence(
        "engraved plate (hand: 0 < removed < 192 mm3)",
        {"volume_mm3": round(volume, 2), "removed_mm3": round(removed, 2)},
    )
    assert 0 < removed < 3 * 8 * 8
