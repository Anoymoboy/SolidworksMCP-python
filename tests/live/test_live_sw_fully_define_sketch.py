"""Check automatic constraints and the resulting perforated plate on SolidWorks."""

import math

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from tests.live.test_live_sw_sketch_edits import _call, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_fully_define_sketch(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    define = tools["fully_define_sketch"]
    missing = await _call(define, {}, "No sketch open")
    assert (
        missing["status"] == "error" and missing["error_type"] == "no_active_sketch"
    ), missing

    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(10, 20, 70, 60)).is_success
    assert (await adapter.add_circle(32, 36, 5)).is_success
    check = tools["check_sketch_fully_defined"]
    assert (await check())["sketch"]["definition_state"] == "under_defined"
    result = await _call(define, {}, "Define the rectangle and circle from the origin")
    assert result["status"] == "success", result
    data = result["data"]
    assert data["state_before"] == "under_defined"
    assert data["state_after"] == "fully_defined"
    assert data["dimensions_added"] >= 5
    assert (await check())["sketch"]["definition_state"] == "fully_defined"

    assert (await adapter.exit_sketch()).is_success
    extrusion = await adapter.create_extrusion(ExtrusionParameters(depth=10))
    assert extrusion.is_success, extrusion.error
    mass = await adapter.get_body_mass_properties()
    assert mass.is_success, mass.error
    volume = sum(body["volume_mm3"] for body in mass.data["bodies"])
    assert volume == pytest.approx((60 * 40 - math.pi * 5**2) * 10, rel=0.001)
