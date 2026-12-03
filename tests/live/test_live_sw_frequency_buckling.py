"""Frequency and buckling studies (add-frequency-buckling-studies), on real SolidWorks.

A 20 x 20 x 400 mm Plain Carbon Steel bar along +X (sketched on the Right
Plane), fixed at x = 0, through the MCP tools as an agent would call them.

Phase A, ``test_study_types_and_setup_rules``:

- a frequency study with ``modes: 4`` reads back 4, and is still a
  frequency study with 4 modes after ``set_study_material`` (which
  re-creates an empty study);
- it runs with a fixture and no load; a load added afterwards is noted as
  pre-stressing the part;
- a buckling study reads back 1 mode by default and is refused by
  ``run_study`` without a load;
- ``modes`` on a static study is refused with ``invalid_input``.

Run it with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_frequency_buckling.py::test_study_types_and_setup_rules

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``); needs a licence that includes Simulation.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _ok, _part_template

_SIDE, _LENGTH = 20.0, 400.0  # mm
_FIXED, _FREE = [0.0, 0.0, 0.0], [_LENGTH, 0.0, 0.0]  # end-face centres


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.simulation import register_simulation_tools

    mcp = FastMCP("frequency-buckling-live")
    await register_simulation_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _bar(adapter: Any) -> None:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Right Plane")).is_success
    h = _SIDE / 2
    assert (await adapter.add_rectangle(-h, -h, h, h)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=_LENGTH))
    assert made.is_success, made.error


def _entry(listed: dict[str, Any], name: str) -> dict[str, Any]:
    return next(s for s in listed["studies"] if s["name"] == name)


@pytest.mark.asyncio
async def test_study_types_and_setup_rules(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _bar(adapter)

    created = await _ok(
        tools["create_study"],
        {"name": "Modes", "study_type": "frequency", "modes": 4},
        "frequency study, 4 modes",
    )
    assert (created["study_type"], created["modes"]) == ("frequency", 4)
    await _ok(
        tools["set_study_material"],
        {"material_name": "Plain Carbon Steel"},
        "material (re-creates the empty study)",
    )
    kept = _entry(await _ok(tools["list_studies"], None, "still frequency"), "Modes")
    assert (kept["study_type"], kept["modes"]) == ("frequency", 4)
    await _ok(tools["add_fixture"], {"faces": [_FIXED]}, "fixture at x = 0")
    await _ok(tools["run_study"], None, "frequency study runs with no load")
    load = await tools["add_load"](
        {"faces": [_FREE], "load_type": "force", "value": 1000}
    )
    evidence("a load on a frequency study", load)
    assert load["status"] == "success" and "pre-stresses" in load["message"]

    buckling = await _ok(
        tools["create_study"],
        {"name": "Buckle", "study_type": "buckling"},
        "buckling study, default modes",
    )
    assert buckling["modes"] == 1
    await _ok(tools["add_fixture"], {"faces": [_FIXED]}, "fixture at x = 0")
    refused = await tools["run_study"]()
    evidence("buckling without a load", refused)
    assert refused["status"] == "error" and "a load (add_load)" in refused["message"]

    static = await tools["create_study"]({"name": "Static", "modes": 3})
    evidence("modes on a static study", static)
    assert static["status"] == "error" and static["error_type"] == "invalid_input"
    listed = await _ok(tools["list_studies"], None, "list_studies")
    assert [s["name"] for s in listed["studies"]] == ["Modes", "Buckle"]
