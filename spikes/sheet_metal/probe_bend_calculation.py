"""Probe: bend allowance, bend deduction, K-factor and gauge tables.

An open L profile (legs about 50 and 30 mm), 20 mm deep, 2 mm thick, R2,
built as a base flange with each bend calculation. The folded body box gives
the outer legs A and B; the flattened body box gives the flat length. Checks:

- K-factor K:      flat = (A - (r+t)) + (B - (r+t)) + pi/2 * (r + K t)
- bend allowance:  flat = (A - (r+t)) + (B - (r+t)) + BA
- bend deduction:  flat = A + B - BD

Then: change an existing part's calculation through the Sheet-Metal feature
(SetCustomBendAllowance + ModifyDefinition), add an edge flange to a
bend-deduction part to see whether it follows the part's default, and build
from the installed sample gauge table.

Run from the repo root with SolidWorks open and idle::

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_bend_calculation.py
"""

from __future__ import annotations

import asyncio
import math

from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _feature_count
from solidworks_mcp.tools import register_tools

T, R = 2.0, 2.0
GAUGE_DIR = (
    r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\english"
    r"\Sheet Metal Gauge Tables"
)
GAUGE_TABLE = GAUGE_DIR + r"\k-factor mm sample.xlsx"


def body_box(adapter) -> list[float]:
    """Sorted extents (mm) of the part's first solid body."""
    model = adapter.currentModel
    bodies = sm._flag(model, "GetBodies2").GetBodies2(0, True)
    body = sm._flag(bodies[0], "GetBodyBox")
    box = list(body.GetBodyBox())
    return sorted(round((box[i + 3] - box[i]) * 1000, 4) for i in range(3))


async def l_profile(adapter) -> str:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert (await adapter.add_line(0, 30, 0, 0)).is_success
    assert (await adapter.add_line(0, 0, 50, 0)).is_success
    assert (await adapter.exit_sketch()).is_success
    return sketch.data


def allowance(adapter, kind: str, value: float):
    manager = sm._flag(adapter.currentModel.FeatureManager, "CreateCustomBendAllowance")
    a = manager.CreateCustomBendAllowance()
    if kind == "k_factor":
        a.Type = 2
        a.KFactor = value
    elif kind == "bend_allowance":
        a.Type = 3
        a.BendAllowance = value / 1000
    elif kind == "bend_deduction":
        a.Type = 4
        a.BendDeduction = value / 1000
    elif kind == "bend_table":
        a.Type = 1
        a.BendTableFile = value
    return a


def build(adapter, sketch_name: str, kind: str, value, gauge: str | None = None):
    def _op():
        sketch = sm._select_feature_by_name(adapter, sketch_name)
        assert sketch is not None
        before = _feature_count(adapter)
        manager = sm._flag(
            adapter.currentModel.FeatureManager, "CreateDefinition", "CreateFeature"
        )
        data = sm._flag(
            manager.CreateDefinition(34), "Initialize", "GetTableThicknesses"
        )
        data.Initialize(
            False, True, allowance(adapter, kind, value), False, 1, True, 0.5, 0.0, 0.0
        )
        info = {}
        if gauge is not None:
            data.UseGaugeTable = True
            data.GaugeTablePath = GAUGE_TABLE
            info["thicknesses"] = list(data.GetTableThicknesses() or [])
            data.ThicknessTableName = gauge
            info["table_thickness"] = data.TableThickness
            info["table_radius"] = data.TableRadius
            info["table_k"] = data.TableKFactor
        else:
            data.Thickness = T / 1000
            data.BendRadius = R / 1000
        data.D1EndConditionDistance = 0.020
        feature = manager.CreateFeature(data)
        info["built"] = feature is not None and _feature_count(adapter) > before
        sm._flag(adapter.currentModel, "ForceRebuild3").ForceRebuild3(True)
        return info

    r = adapter._handle_com_operation("probe_build", _op)
    return r.data if r.is_success else {"error": r.error}


def edit_sheet_metal(adapter, kind: str, value) -> dict:
    def _op():
        model = adapter.currentModel
        feature = adapter._sm_first("SheetMetal")
        sm._flag(feature, "GetDefinition", "ModifyDefinition")
        data = sm._flag(feature.GetDefinition(), "SetCustomBendAllowance")
        data.SetCustomBendAllowance(allowance(adapter, kind, value))
        ok = feature.ModifyDefinition(data, model, sm._null_callout())
        sm._flag(model, "ForceRebuild3").ForceRebuild3(True)
        return {"modify_ok": ok}

    r = adapter._handle_com_operation("probe_edit", _op)
    return r.data if r.is_success else {"error": r.error}


async def measure(adapter, t) -> dict:
    params = await t["get_sheet_metal_parameters"]()
    folded = adapter._handle_com_operation("box", lambda: body_box(adapter)).data
    await t["set_sheet_metal_flat"]({"flat": True})
    flat = adapter._handle_com_operation("box", lambda: body_box(adapter)).data
    await t["set_sheet_metal_flat"]({"flat": False})
    return {"params": params.get("data", params), "folded": folded, "flat": flat}


def expected(kind: str, value, a: float, b: float, t=T, r=R) -> float:
    if kind == "k_factor":
        return a + b - 2 * (r + t) + math.pi / 2 * (r + value * t)
    if kind == "bend_allowance":
        return a + b - 2 * (r + t) + value
    return a + b - value


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    mcp = FastMCP("probe")
    await register_tools(mcp, adapter, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}

    for kind, value in (
        ("k_factor", 0.4),
        ("bend_allowance", 3.0),
        ("bend_deduction", 3.5),
    ):
        sketch = await l_profile(adapter)
        info = build(adapter, sketch, kind, value)
        m = await measure(adapter, t)
        folded = m["folded"]
        a, b = (folded[2], folded[1]) if folded else (None, None)
        exp = expected(kind, value, a, b) if a else None
        print(f"{kind} {value}: {info} {m} expected_flat={exp}")

        if kind == "k_factor":
            # Edit the existing part to bend deduction 3.5.
            print("  edit -> BD 3.5:", edit_sheet_metal(adapter, "bend_deduction", 3.5))
            m2 = await measure(adapter, t)
            print(f"  after edit: {m2} expected_flat={a + b - 3.5}")
        if kind == "bend_deduction":
            # Edge flange on the 50 mm leg's far edge: does it follow BD?
            flange = await t["add_edge_flange"](
                {"edge_points_mm": [[50, 0, 10]], "length_mm": 15}
            )
            print("  edge flange:", flange["status"], flange.get("message"))
            m3 = await measure(adapter, t)
            print(f"  with flange: {m3}")
        await t["close_model"]({"save": False})

    # Bend table type (installed sample) and a gauge table.
    sketch = await l_profile(adapter)
    info = build(
        adapter, sketch, "bend_table", GAUGE_DIR + r"\bend deduction mm sample.xlsx"
    )
    print("bend_table:", info, await measure(adapter, t))
    await t["close_model"]({"save": False})

    sketch = await l_profile(adapter)
    info = build(adapter, sketch, "k_factor", 0.5, gauge="Gauge 10")
    print("gauge table:", info, await measure(adapter, t))
    await t["close_model"]({"save": False})


if __name__ == "__main__":
    asyncio.run(main())
