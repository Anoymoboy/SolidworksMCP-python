r"""Pattern and mirror assembly components (add-component-patterns), on real SolidWorks.

A 40 x 30 x 20 mm block is inserted with its centre at (50, 0, 0) mm (x
30..70, y -15..15, z -10..10). The tools go through MCP as an agent would
call them, each new instance's centre of mass read back:

- linear: 3 in all, 60 mm apart, along the top-back edge (50, 15, 10)
  reversed: two new blocks whose centres are 60 and 120 mm from the
  original along x;
- circular: 4 in all about the vertical edge (70, 15, 0): three new blocks,
  each centre 25 mm from that axis in x-y;
- mirror about the Right Plane: a copy centred at (-50, 0, 0);
- an unknown component and a point on no edge are refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_component_patterns.py::test_blocks_patterned_and_mirrored

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math

import pytest

from tests.live.test_live_sw_component_mass import _part
from tests.live.test_live_sw_exploded_views import _call, _tools


@pytest.mark.asyncio
async def test_blocks_patterned_and_mirrored(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    block = str(tmp_path / "pattern_block.SLDPRT")
    await _part(scratch, block, 40, 30, 20)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(block, 50.0, 0.0, 0.0)).is_success
    seed = (await adapter.list_components()).data[0]

    linear = await _call(
        tools["pattern_components_linear"],
        {
            "components": [seed],
            "edge_point_mm": [50, 15, 10],
            "count": 3,
            "spacing_mm": 60,
            "reverse": True,
        },
        "linear pattern, 3 at 60 mm",
    )
    circular = await _call(
        tools["pattern_components_circular"],
        {"components": [seed], "axis_edge_point_mm": [70, 15, 0], "count": 4},
        "circular pattern, 4 about the edge at (70, 15)",
    )
    mirrored = await _call(
        tools["mirror_components"],
        {"components": [seed], "plane": "Right Plane"},
        "mirror about the Right Plane",
    )
    unknown = await _call(
        tools["mirror_components"],
        {"components": ["nothing-9"], "plane": "Right Plane"},
        "unknown component",
    )
    off = await _call(
        tools["pattern_components_linear"],
        {
            "components": [seed],
            "edge_point_mm": [500, 500, 500],
            "count": 2,
            "spacing_mm": 10,
        },
        "a point on no edge",
    )

    assert linear["status"] == "success", linear
    xs = sorted(abs(c[0] - 50.0) for c in linear["data"]["added"].values())
    assert xs == pytest.approx([60.0, 120.0], abs=0.05)
    assert all(
        abs(c[1]) < 0.05 and abs(c[2]) < 0.05 for c in linear["data"]["added"].values()
    )
    assert circular["status"] == "success" and len(circular["data"]["added"]) == 3
    for c in circular["data"]["added"].values():
        assert math.hypot(c[0] - 70.0, c[1] - 15.0) == pytest.approx(25.0, abs=0.05)
    assert list(mirrored["data"]["added"].values()) == [
        pytest.approx([-50.0, 0.0, 0.0], abs=0.05)
    ]
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
    assert off["status"] == "error" and off["error_type"] == "invalid_input"
