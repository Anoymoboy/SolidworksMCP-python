"""Probe round 2: what round 1 left open.

1. Changing an existing part's bend calculation. Round 1's
   SetCustomBendAllowance + ModifyDefinition returned True and changed nothing.
   Routes: (a) AccessSelections first, (b) edit the object GetCustomBendAllowance
   returns and set it back, (c) the BendAllowanceType / BendAllowance / KFactor
   properties of ISheetMetalFeatureData.
2. An edge flange on a bend-deduction part (round 1: built with K 0.5) given
   a copy of the part's allowance: expect flat 95 - 2 * 3.5 = 88.0.
3. Gauge table: the aluminium metric sample, Gauge 10.
4. Bend tables: the metric .btl and the metric base bend table.

Run from the repo root with SolidWorks open and idle::

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_bend_calculation_2.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from fastmcp import FastMCP  # noqa: E402
from probe_bend_calculation import (  # noqa: E402
    allowance,
    build,
    l_profile,
    measure,
)

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks import sheet_metal as sm  # noqa: E402
from solidworks_mcp.tools import register_tools  # noqa: E402

LANG = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\english"
ALU = LANG + r"\Sheet Metal Gauge Tables\sample table - aluminum - metric units.xlsx"
BTL = LANG + r"\Sheetmetal Bend Tables\metric sample.btl"
BASE_XLSX = LANG + r"\Sheetmetal Bend Tables\metric base bend table.xlsx"


def edit(adapter, route: str) -> dict:
    """Switch the part to bend deduction 3.5 by one route."""

    def _op():
        model = adapter.currentModel
        feature = adapter._sm_first("SheetMetal")
        sm._flag(feature, "GetDefinition", "ModifyDefinition")
        data = sm._flag(
            feature.GetDefinition(),
            "SetCustomBendAllowance",
            "GetCustomBendAllowance",
            "AccessSelections",
            "ReleaseSelectionAccess",
        )
        out = {}
        if route != "props_no_access":
            out["access"] = data.AccessSelections(model, sm._null_callout())
        if route in ("set_new", "props_no_access") and route == "set_new":
            data.SetCustomBendAllowance(allowance(adapter, "bend_deduction", 3.5))
        elif route == "edit_returned":
            a = data.GetCustomBendAllowance()
            a.Type = 4
            a.BendDeduction = 0.0035
            data.SetCustomBendAllowance(a)
        else:  # props / props_no_access
            data.BendAllowanceType = 4
            data.BendAllowance = 0.0035
        out["modify_ok"] = feature.ModifyDefinition(data, model, sm._null_callout())
        sm._flag(model, "ForceRebuild3").ForceRebuild3(True)
        re = sm._flag(feature.GetDefinition(), "GetCustomBendAllowance")
        a2 = re.GetCustomBendAllowance()
        out["read_back"] = {
            "BendAllowanceType": re.BendAllowanceType,
            "BendAllowance": re.BendAllowance,
            "allowance.Type": a2.Type if a2 else None,
            "allowance.BendDeduction": a2.BendDeduction if a2 else None,
        }
        return out

    r = adapter._handle_com_operation("probe_edit", _op)
    return r.data if r.is_success else {"error": r.error}


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    mcp = FastMCP("probe")
    await register_tools(mcp, adapter, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}

    # 1. edit routes, each on a fresh K 0.4 part (flat 76.3982 -> 76.5 wanted)
    for route in ("set_new", "edit_returned", "props", "props_no_access"):
        sketch = await l_profile(adapter)
        build(adapter, sketch, "k_factor", 0.4)
        result = edit(adapter, route)
        m = await measure(adapter, t)
        print(f"edit {route}: {result} flat={m['flat']} want 76.5")
        await t["close_model"]({"save": False})

    # 2. edge flange given the part's allowance
    sketch = await l_profile(adapter)
    build(adapter, sketch, "bend_deduction", 3.5)
    original = adapter._sm_bend_allowance
    adapter._sm_bend_allowance = lambda _k: allowance(adapter, "bend_deduction", 3.5)
    flange = await t["add_edge_flange"](
        {"edge_points_mm": [[50, 0, 10]], "length_mm": 15}
    )
    adapter._sm_bend_allowance = original
    m = await measure(adapter, t)
    print(
        f"flange with BD copy: {flange['status']} folded={m['folded']} flat={m['flat']} want 88.0"
    )
    await t["close_model"]({"save": False})

    # 3. gauge table
    import probe_bend_calculation

    probe_bend_calculation.GAUGE_TABLE = ALU
    for gauge in ("Gauge 10", "Gauge 14", "Gauge 99"):
        sketch = await l_profile(adapter)
        info = build(adapter, sketch, "k_factor", 0.5, gauge=gauge)
        m = await measure(adapter, t)
        print(
            f"gauge {gauge}: {info} folded={m['folded']} flat={m['flat']} params={m['params']}"
        )
        await t["close_model"]({"save": False})

    # 4. bend tables
    for label, path in (("btl", BTL), ("base xlsx", BASE_XLSX)):
        sketch = await l_profile(adapter)
        info = build(adapter, sketch, "bend_table", path)
        m = await measure(adapter, t)
        print(
            f"bend table {label}: {info} folded={m['folded']} flat={m['flat']} params={m['params']}"
        )
        await t["close_model"]({"save": False})


if __name__ == "__main__":
    asyncio.run(main())
