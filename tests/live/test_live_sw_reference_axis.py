r"""A reference axis off the origin, on real SolidWorks.

A 60 x 40 mm block 10 mm deep (24 000 mm³), sketched on Front from the
origin. Through MCP, as an agent calls it:

- ``create_axis`` through [60, 20, 0] along z puts the axis on the block's
  right face; read back it runs through that point along [0, 0, 1];
- ``pattern_circular`` of the block, 2 instances over 360° about that axis,
  turns a copy onto x 60..120 that shares the face: 48 000 mm³;
- an axis through two points, and one along a direction, read back as asked;
- ``through_mm`` without a direction is ``invalid_input``.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_reference_axis.py::test_an_axis_off_the_origin

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_configurations import _block, _call, _tools, _volume


@pytest.mark.asyncio
async def test_an_axis_off_the_origin(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _block(adapter)
    await _volume(adapter, "block", 24000.0)

    edge = await _call(
        tools["create_axis"],
        {"through_mm": [60, 20, 0], "reference": "z"},
        "create_axis through [60, 20, 0] along z",
    )
    assert edge["status"] == "success", edge
    axis = edge["axis"]
    assert axis["direction"] in ([0.0, 0.0, 1.0], [0.0, 0.0, -1.0])
    assert axis["start_mm"][:2] == pytest.approx([60.0, 20.0], abs=1e-3)

    turned = await _call(
        tools["pattern_circular"],
        {
            "features": ["Boss-Extrude1"],
            "axis": axis["name"],
            "count": 2,
            "angle": 360,
        },
        "pattern_circular about it",
    )
    assert turned["status"] == "success", turned
    await _volume(adapter, "block and its turned copy", 48000.0)

    two = await _call(
        tools["create_axis"],
        {"through_mm": [0, 0, 0], "to_mm": [60, 40, 10]},
        "create_axis through two points",
    )
    assert two["status"] == "success", two
    assert two["axis"]["end_mm"] == pytest.approx([60.0, 40.0, 10.0], abs=1e-3)

    slanted = await _call(
        tools["create_axis"],
        {"through_mm": [30, 20, 5], "direction": [1, 1, 0]},
        "create_axis along [1, 1, 0]",
    )
    assert slanted["status"] == "success", slanted
    assert slanted["axis"]["direction"] == pytest.approx(
        [0.707107, 0.707107, 0.0], abs=1e-6
    )

    bad = await _call(
        tools["create_axis"], {"through_mm": [0, 0, 0]}, "through_mm alone"
    )
    assert bad["status"] == "error" and bad["error_type"] == "invalid_input", bad
