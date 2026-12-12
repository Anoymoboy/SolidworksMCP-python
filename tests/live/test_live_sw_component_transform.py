"""Place, turn and read back assembly components, on real SolidWorks.

A 40 x 30 x 20 mm block drawn from its origin (centre of mass at (20, 15, 10)
mm in its own coordinates) is saved and inserted twice. Through the MCP tools,
as an agent calls them:

- ``insert_component`` with ``anchor: origin`` and ``rotation: [0, 0, 90]``
  puts the second block's origin at (100, 0, 0) turned about Z: its centre of
  mass reads (85, 20, 10);
- ``set_component_transform`` moves its centre to (0, 100, 0) turned about X,
  and moves the fixed first block by its origin;
- ``get_component_transform`` reads each placement back;
- a coincident mate holds the second block: a move off the mated plane
  reports ``moved_as_asked: false``; an unknown name is ``not_found``.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_component_transform.py::test_place_and_turn_components

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_component_mass import _part
from tests.live.test_live_sw_run_gaps import _ok, _tools


def _close(actual: list[float], expected: list[float], tol: float = 0.01) -> bool:
    return all(abs(a - e) <= tol for a, e in zip(actual, expected, strict=True))


async def _centre_of_mass(tools: dict, name: str) -> list[float]:
    mass = await _ok(
        tools["get_component_mass_properties"], {"components": [name]}, f"{name} mass"
    )
    return mass["data"]["components"][0]["center_of_mass_mm"]


@pytest.mark.asyncio
async def test_place_and_turn_components(scratch, tmp_path):
    tools = await _tools(scratch.adapter)
    block = str(tmp_path / "turn_block.SLDPRT")
    await _part(scratch, block, 40, 30, 20)
    await _ok(tools["create_assembly"], {"name": "TurnAssembly"}, "create_assembly")
    first = await _ok(tools["insert_component"], {"file_path": block}, "insert fixed")
    second = await _ok(
        tools["insert_component"],
        {"file_path": block, "x": 100, "rotation": [0, 0, 90], "anchor": "origin"},
        "insert turned by origin",
    )
    fixed_name = first["component"]["component"]
    name = second["component"]["component"]
    placed = second["component"]["transform"]
    assert first["component"]["transform"]["fixed"] is True
    assert _close(placed["origin_mm"], [100, 0, 0])
    assert _close(placed["rotation_deg"], [0, 0, 90])
    assert _close(await _centre_of_mass(tools, name), [85, 20, 10])

    moved = await _ok(
        tools["set_component_transform"],
        {"component": name, "position": [0, 100, 0], "rotation": [90, 0, 0]},
        "move centre and turn about X",
    )
    assert moved["transform"]["moved_as_asked"] is True
    assert _close(moved["transform"]["center_mm"], [0, 100, 0])
    assert _close(await _centre_of_mass(tools, name), [0, 100, 0])

    read = await _ok(tools["get_component_transform"], {"component": name}, "read back")
    assert _close(read["transform"]["rotation_deg"], [90, 0, 0])
    assert _close(read["transform"]["center_mm"], [0, 100, 0])

    fixed = await _ok(
        tools["set_component_transform"],
        {"component": fixed_name, "position": [-100, 0, 0], "anchor": "origin"},
        "move the fixed block",
    )
    assert fixed["transform"]["moved_as_asked"] is True
    assert _close(fixed["transform"]["origin_mm"], [-100, 0, 0])

    await _ok(
        tools["add_mate"],
        {"component_a": fixed_name, "component_b": name, "mate_type": "coincident"},
        "mate Front Planes",
    )
    held = await _ok(
        tools["set_component_transform"],
        {"component": name, "position": [0, 100, 300]},
        "move off the mated plane",
    )
    assert held["transform"]["moved_as_asked"] is False

    unknown = await tools["get_component_transform"]({"component": "nope-9"})
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
