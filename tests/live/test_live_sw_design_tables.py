r"""Design tables (add-design-tables), on real SolidWorks with Excel.

A 60 x 40 x 10 mm block (its depth `D1@Boss-Extrude1`) is built with the
adapter's own tools; the design table tools go through MCP as an agent would
call them, and every configuration's volume is read with the block's
configuration active (0.1 %):

- rows Short 10, Medium 20, Long 30 make three configurations of 24 000,
  48 000 and 72 000 mm³; a dimension the part doesn't have is refused;
- an edit sets Long to 40 (96 000 mm³) and adds XL at 50 (120 000 mm³);
- deleting the table keeps the configurations and their values.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_design_tables.py::test_a_family_of_blocks

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template

DEPTH = "D1@Boss-Extrude1"


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.design_tables import register_design_table_tools

    mcp = FastMCP("design-tables-live")
    await register_design_table_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any] | None, label: str) -> dict[str, Any]:
    result = await (tool() if args is None else tool(args))
    evidence(label, result)
    return result


async def _volumes(adapter: Any, configs: list[str]) -> dict[str, float]:
    out = {}
    for config in configs:
        assert (await adapter.activate_configuration(config)).is_success
        mass = await adapter.get_body_mass_properties()
        assert mass.is_success, mass.error
        out[config] = round(
            sum(b.get("volume_mm3") or 0 for b in mass.data["bodies"]), 2
        )
    return out


@pytest.mark.asyncio
async def test_a_family_of_blocks(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success

    unknown = await _call(
        tools["create_design_table"],
        {"parameters": ["D9@Nothing"], "rows": [{"configuration": "A", "values": [1]}]},
        "create_design_table on a dimension the part lacks",
    )
    made = await _call(
        tools["create_design_table"],
        {
            "parameters": [DEPTH],
            "rows": [
                {"configuration": "Short", "values": [10]},
                {"configuration": "Medium", "values": [20]},
                {"configuration": "Long", "values": [30]},
            ],
        },
        "create_design_table Short 10, Medium 20, Long 30",
    )
    assert unknown["status"] == "error", unknown
    assert made["status"] == "success", made
    assert made["data"]["values"] == {
        "Short": {DEPTH: pytest.approx(10.0)},
        "Medium": {DEPTH: pytest.approx(20.0)},
        "Long": {DEPTH: pytest.approx(30.0)},
    }
    volumes = await _volumes(adapter, ["Short", "Medium", "Long"])
    evidence("volumes (hand: 24000, 48000, 72000 mm^3)", volumes)
    assert volumes == {
        "Short": pytest.approx(24000, rel=0.001),
        "Medium": pytest.approx(48000, rel=0.001),
        "Long": pytest.approx(72000, rel=0.001),
    }

    edited = await _call(
        tools["edit_design_table"],
        {
            "cells": {"Long": {DEPTH: 40}},
            "add_rows": [{"configuration": "XL", "values": [50]}],
        },
        "edit_design_table Long 40, add XL 50",
    )
    assert edited["status"] == "success", edited
    volumes = await _volumes(adapter, ["Long", "XL"])
    evidence("volumes after the edit (hand: 96000, 120000 mm^3)", volumes)
    assert volumes == {
        "Long": pytest.approx(96000, rel=0.001),
        "XL": pytest.approx(120000, rel=0.001),
    }

    deleted = await _call(tools["delete_design_table"], None, "delete_design_table")
    after = await _call(tools["read_design_table"], None, "read_design_table after")
    assert deleted["status"] == "success", deleted
    assert {"Short", "Medium", "Long", "XL"} <= set(deleted["data"]["configurations"])
    assert after["data"]["exists"] is False
    volumes = await _volumes(adapter, ["Medium", "XL"])
    evidence("volumes kept after deleting the table", volumes)
    assert volumes == {
        "Medium": pytest.approx(48000, rel=0.001),
        "XL": pytest.approx(120000, rel=0.001),
    }
