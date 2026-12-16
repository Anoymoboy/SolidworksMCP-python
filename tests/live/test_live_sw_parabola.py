"""Check the length of a parabolic arc on the Front Plane."""

import pytest

from tests.live.test_live_sw_sketch_edits import _call, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_add_parabola(scratch):
    """The scratch fixture closes the new part without saving it."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    try:
        points = {
            "focus_x": 0,
            "focus_y": 10,
            "apex_x": 0,
            "apex_y": 0,
            "start_x": -20,
            "start_y": 10,
            "end_x": 20,
            "end_y": 10,
        }
        result = await _call(
            tools["add_parabola"],
            points,
            "add_parabola y = x^2/40 from -20 to 20 mm (expected 45.912 mm)",
        )
        assert result["status"] == "success", result
        assert result["parabola"]["length_mm"] == pytest.approx(45.912, abs=0.01)
    finally:
        assert (await adapter.exit_sketch()).is_success
