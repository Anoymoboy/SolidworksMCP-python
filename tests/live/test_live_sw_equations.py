"""Global variables and equations (add-configurations-equations, phase B), on real SolidWorks.

A 60 x 40 mm rectangle on the Front Plane extruded 10 mm (24 000 mm³; the
depth is ``D1@Boss-Extrude1``) is built with the adapter's own tools; the
equations go through the MCP tools as an agent would call them, and each
volume is checked against a hand value (0.1 %):

- a depth driven by a variable: ``"Depth" = 10`` and
  ``"D1@Boss-Extrude1" = "Depth"`` (24 000 mm³), then ``edit_equation`` sets
  ``"Depth" = 25``: ``list_equations`` reads 25 for both, ``get_dimension``
  25 mm and the volume is 60 000 mm³;
- refusals and deleting the driver: ``"D9@Nothing" = 5`` and an edit to an
  unknown name are errors with the list unchanged; deleting ``Depth`` while
  the driver uses it is refused; the driver deleted by name leaves the depth
  at its last value, and editing ``Depth`` no longer moves it.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_equations.py::test_a_depth_driven_by_a_variable

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_configurations import _block, _call, _tools, _volume

DEPTH = "D1@Boss-Extrude1"
VARIABLE = '"Depth" = 10'
DRIVER = f'"{DEPTH}" = "Depth"'


async def _listed(tools: dict[str, Any], label: str) -> list[dict[str, Any]]:
    result = await tools["list_equations"]()
    evidence(label, result)
    assert result["status"] == "success", result
    return result["data"]["equations"]


async def _driven(tools: dict[str, Any]) -> None:
    variable = await _call(tools["add_equation"], {"equation": VARIABLE}, "add Depth")
    assert variable["status"] == "success", variable
    assert variable["data"]["value"] == pytest.approx(10.0)
    assert variable["data"]["global_variable"] is True
    driver = await _call(tools["add_equation"], {"equation": DRIVER}, "add the driver")
    assert driver["status"] == "success", driver
    assert driver["data"]["name"] == DEPTH
    assert driver["data"]["value"] == pytest.approx(10.0)


@pytest.mark.asyncio
async def test_a_depth_driven_by_a_variable(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _block(adapter)
    await _driven(tools)
    await _volume(adapter, "depth 10 mm by equation", 24000.0)

    edited = await _call(
        tools["edit_equation"],
        {"name": "Depth", "equation": '"Depth" = 25'},
        "edit_equation Depth = 25",
    )
    assert edited["status"] == "success", edited
    assert edited["data"]["previous"] == VARIABLE
    assert edited["data"]["value"] == pytest.approx(25.0)

    rows = await _listed(tools, "list_equations after the edit")
    assert [r["value"] for r in rows] == [pytest.approx(25.0), pytest.approx(25.0)]
    depth = await _call(tools["get_dimension"], {"name": DEPTH}, "get_dimension")
    assert depth["dimension"]["value"] == pytest.approx(25.0)
    await _volume(adapter, "depth 25 mm by equation", 60000.0)


@pytest.mark.asyncio
async def test_refusals_and_deleting_the_driver(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _block(adapter)
    await _driven(tools)
    before = await _listed(tools, "list_equations before")

    bad = await _call(
        tools["add_equation"], {"equation": '"D9@Nothing" = 5'}, "add a bad equation"
    )
    assert bad["status"] == "error" and bad["error_type"] == "operation_failed", bad
    unknown = await _call(
        tools["edit_equation"],
        {"name": "Depth", "equation": '"Depth" = "Nope" * 2'},
        "edit Depth to an unknown name",
    )
    assert unknown["status"] == "error", unknown
    used = await _call(
        tools["delete_equation"], {"name": "Depth"}, "delete Depth (still used)"
    )
    assert used["status"] == "error" and used["error_type"] == "invalid_input", used
    assert await _listed(tools, "list_equations after the refusals") == before
    await _volume(adapter, "unchanged", 24000.0)

    deleted = await _call(
        tools["delete_equation"], {"name": DEPTH}, "delete the driver by name"
    )
    assert deleted["status"] == "success", deleted
    assert [r["equation"] for r in deleted["data"]["equations"]] == [VARIABLE]

    moved = await _call(
        tools["edit_equation"],
        {"index": 0, "equation": '"Depth" = 40'},
        "edit Depth = 40 with no driver",
    )
    assert moved["status"] == "success", moved
    depth = await _call(tools["get_dimension"], {"name": DEPTH}, "get_dimension")
    assert depth["dimension"]["value"] == pytest.approx(10.0)
    await _volume(adapter, "depth keeps 10 mm", 24000.0)
