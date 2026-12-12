r"""Lock and limit mates through ``add_mate``, on real SolidWorks.

Three 40 x 30 x 20 mm blocks go into an assembly (the first fixed). Through
MCP, as an agent would call it:

- block 2 gets a limit distance mate between the Front Planes (30 mm,
  between 10 and 50 mm); SOLIDWORKS names it ``LimitDistance1`` and
  ``list_mates`` reads back the limits 10 and 50 mm;
- block 3 gets a limit angle mate between the Right Planes (30 degrees,
  between 10 and 60) and then a lock mate to block 1; ``list_mates`` reports
  ``Lock1`` and the angle limits;
- moving block 3 with ``set_component_transform`` is held by the lock mate;
- a distance outside its limits is refused before SOLIDWORKS is called.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_lock_limit_mates.py::test_lock_and_limit_mates

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_mates import _call, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_lock_and_limit_mates(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    path = str(tmp_path / "limit_block.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    assert (await adapter.create_assembly()).is_success
    for z in (0.0, 0.06, 0.12):
        assert (await adapter.insert_component(path, 0.0, 0.0, z)).is_success
    first, second, third = (await adapter.list_components()).data[:3]
    tools = await _tools(adapter)

    distance = await _call(
        tools["add_mate"],
        {
            "component_a": first,
            "component_b": second,
            "mate_type": "distance",
            "distance": 30,
            "min_distance": 10,
            "max_distance": 50,
        },
        "limit distance mate",
    )
    angle = await _call(
        tools["add_mate"],
        {
            "component_a": first,
            "component_b": third,
            "entity_a": "Right Plane",
            "entity_b": "Right Plane",
            "mate_type": "angle",
            "angle": 30,
            "min_angle": 10,
            "max_angle": 60,
        },
        "limit angle mate",
    )
    lock = await _call(
        tools["add_mate"],
        {"component_a": first, "component_b": third, "mate_type": "lock"},
        "lock mate",
    )
    listed = await _call(tools["list_mates"], None, "list_mates")
    moved = await _call(
        tools["set_component_transform"],
        {"component": third, "position": [0, 300, 0]},
        "move the locked block",
    )
    outside = await _call(
        tools["add_mate"],
        {
            "component_a": first,
            "component_b": second,
            "mate_type": "distance",
            "distance": 80,
            "min_distance": 10,
            "max_distance": 50,
        },
        "distance outside its limits",
    )

    assert distance["status"] == "success", distance
    assert distance["mate"]["limits"] == pytest.approx({"min": 10.0, "max": 50.0})
    assert angle["mate"]["limits"] == pytest.approx({"min": 10.0, "max": 60.0})
    assert lock["status"] == "success", lock
    mates = {m["name"]: m for m in listed["data"]["mates"]}
    assert mates["LimitDistance1"]["limits"] == pytest.approx(
        {"min": 10.0, "max": 50.0}
    )
    assert mates["LimitAngle1"]["limits"] == pytest.approx({"min": 10.0, "max": 60.0})
    assert mates["Lock1"]["type"] == "lock"
    assert sorted(mates["Lock1"]["components"]) == sorted([first, third])
    assert moved["transform"]["moved_as_asked"] is False, moved
    assert outside["status"] == "error" and "must lie between" in outside["message"]
    assert outside["error_type"] == "invalid_input"
