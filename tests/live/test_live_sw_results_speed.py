"""Results reads that stay quick on a fine mesh, on real SolidWorks.

A 10 x 10 x 100 mm steel cantilever (100 N on the free end) is meshed at
1 mm, about 130 000 nodes. Through the MCP tools as an agent would call them:

- ``get_study_results`` with ``reactions: false`` gives the same results as
  the full read except ``reaction_force_n`` (null), and takes a fraction of
  the time: SolidWorks works the reactions out at every node;
- ``probe_study_results`` at a point on a side face reads only that face and
  gives the same node and values as a read of the whole body;
- ``list_model_dimensions`` still lists the depth (method flags are now set
  on first use).

Run it with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_results_speed.py::test_fine_mesh_reads

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import time
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _bar, _ok, _tools


async def _timed(label: str, call: Any, args: dict[str, Any]) -> tuple[dict, float]:
    start = time.perf_counter()
    data = await _ok(call, args, label)
    took = time.perf_counter() - start
    evidence(f"{label} seconds", round(took, 2))
    return data, took


@pytest.mark.asyncio
async def test_fine_mesh_reads(scratch):
    from fastmcp import FastMCP

    from solidworks_mcp.adapters.solidworks.simulation import (
        SimulationSession,
        _out_int,
    )
    from solidworks_mcp.adapters.solidworks.simulation_probe import (
        _results_for,
        model_entities,
        nearest_node,
        node_rows,
    )
    from solidworks_mcp.tools.engineering_data import register_engineering_data_tools

    adapter = scratch.adapter
    tools = await _tools(adapter)
    fixed_end, free_end = await _bar(adapter, tools)
    await _ok(tools["create_study"], {"name": "Fine"})
    await _ok(tools["set_study_material"], {"material_name": "Plain Carbon Steel"})
    await _ok(tools["add_fixture"], {"faces": [fixed_end]})
    await _ok(
        tools["add_load"],
        {
            "faces": [free_end],
            "load_type": "force",
            "value": 100,
            "direction": "Top Plane",
            "reverse": True,
        },
    )
    mesh = await _ok(tools["mesh_study"], {"element_size_mm": 1.0})
    assert mesh["node_count"] > 100_000
    await _ok(tools["run_study"])

    full, full_s = await _timed("results", tools["get_study_results"], {})
    quick, quick_s = await _timed(
        "results, reactions false", tools["get_study_results"], {"reactions": False}
    )
    assert full["reaction_force_n"]["y"] == pytest.approx(100.0, rel=0.01)
    assert quick["reaction_force_n"] is None
    assert {k: v for k, v in quick.items() if k != "reaction_force_n"} == {
        k: v for k, v in full.items() if k != "reaction_force_n"
    }
    assert quick_s < full_s / 3

    point = [50.0, 5.0, 0.0]  # on the y = +5 side face
    probe, probe_s = await _timed(
        "probe", tools["probe_study_results"], {"points": [point]}
    )
    got = probe["points"][0]

    # The same point read the old way, from the whole body.
    sess = SimulationSession(adapter)
    target = sess.study(None)
    results = sess.flag(
        target.Results, "GetDisplacementForEntities", "GetStressForEntities2"
    )
    mesh_obj = sess.flag(target.Mesh, "GetNodeDataFromEntity")
    _label, body, _data = model_entities(adapter)[0]
    start = time.perf_counter()
    node, _at, distance = nearest_node(
        node_rows(mesh_obj.GetNodeDataFromEntity(body, _out_int())), point
    )
    values = _results_for(sess, results, body)
    body_s = time.perf_counter() - start
    evidence(
        "whole-body read",
        {"seconds": round(body_s, 2), "node": node, "distance_mm": distance},
    )
    assert got["node"] == node
    assert got["von_mises_mpa"] == pytest.approx(values["von_mises"][node], abs=1e-4)
    assert got["displacement_mm"]["resultant"] == pytest.approx(
        values["resultant"][node], abs=1e-7
    )
    assert probe_s < body_s

    mcp = FastMCP("dims")
    await register_engineering_data_tools(mcp, adapter, {})
    dims = {t.name: t.fn for t in await mcp.list_tools()}["list_model_dimensions"]
    listed = await dims()
    evidence("list_model_dimensions", listed)
    assert "D1@Boss-Extrude1" in [d["full_name"] for d in listed["data"]]
