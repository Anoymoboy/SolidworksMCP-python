"""Probe round 3: changing an existing part's bend calculation.

Round 2: every edit of the Sheet-Metal feature's data returns True and
changes nothing (read back K 0.4). The base flange is built with
OverrideDefaultBendAllowance = True, so the bend may own its allowance.
Routes, each on a fresh K 0.4 L part (flat 76.3982, want BD 3.5 -> 76.5):

- base_flange: mutate the Base-Flange's GetCustomBendAllowance object, ModifyDefinition
- one_bend: SetCustomBendAllowance on every OneBend sub-feature
- one_bend_default: Sheet-Metal set to BD 3.5, OneBends UseDefaultBendAllowance = True

Run from the repo root with SolidWorks open and idle::

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_bend_calculation_3.py
"""

from __future__ import annotations

import asyncio

from fastmcp import FastMCP
from probe_bend_calculation import allowance, build, l_profile, measure

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.tools import register_tools

DATA_METHODS = (
    "GetCustomBendAllowance",
    "SetCustomBendAllowance",
    "AccessSelections",
    "ReleaseSelectionAccess",
)


def modify(adapter, feature, change) -> bool:
    model = adapter.currentModel
    sm._flag(feature, "GetDefinition", "ModifyDefinition")
    data = sm._flag(feature.GetDefinition(), *DATA_METHODS)
    data.AccessSelections(model, sm._null_callout())
    change(data)
    return bool(feature.ModifyDefinition(data, model, sm._null_callout()))


def describe(adapter) -> list:
    out = []
    for f in adapter._sm_features():
        kind = adapter._sm_type(f)
        if kind in ("SheetMetal", "SMBaseFlange", "OneBend", "SketchBend"):
            sm._flag(f, "GetDefinition")
            d = sm._flag(f.GetDefinition(), "GetCustomBendAllowance")
            a = adapter._attempt(lambda d=d: d.GetCustomBendAllowance())
            out.append(
                {
                    "type": kind,
                    "use_default": adapter._attempt(
                        lambda d=d: d.UseDefaultBendAllowance
                    ),
                    "a.Type": adapter._attempt(lambda a=a: a.Type),
                    "a.K": adapter._attempt(lambda a=a: a.KFactor),
                    "a.BD": adapter._attempt(lambda a=a: a.BendDeduction),
                }
            )
    return out


def route(adapter, name: str) -> dict:
    def _op():
        bd = allowance(adapter, "bend_deduction", 3.5)
        results = []
        for f in adapter._sm_features():
            kind = adapter._sm_type(f)
            if name == "base_flange" and kind == "SMBaseFlange":

                def change(d):
                    a = d.GetCustomBendAllowance()
                    a.Type = 4
                    a.BendDeduction = 0.0035

                results.append((kind, modify(adapter, f, change)))
            if name == "one_bend" and kind in ("OneBend", "SketchBend"):
                results.append(
                    (kind, modify(adapter, f, lambda d: d.SetCustomBendAllowance(bd)))
                )
            if name == "one_bend_default":
                if kind == "SheetMetal":
                    results.append(
                        (
                            kind,
                            modify(adapter, f, lambda d: d.SetCustomBendAllowance(bd)),
                        )
                    )
                if kind in ("OneBend", "SketchBend"):

                    def use_default(d):
                        d.UseDefaultBendAllowance = True

                    results.append((kind, modify(adapter, f, use_default)))
        sm._flag(adapter.currentModel, "ForceRebuild3").ForceRebuild3(True)
        return {"modified": results, "after": describe(adapter)}

    r = adapter._handle_com_operation("probe_route", _op)
    return r.data if r.is_success else {"error": r.error}


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    mcp = FastMCP("probe")
    await register_tools(mcp, adapter, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    for name in ("one_bend", "one_bend_default"):
        sketch = await l_profile(adapter)
        build(adapter, sketch, "k_factor", 0.4)
        if name == "base_flange":
            before = adapter._handle_com_operation("d", lambda: describe(adapter))
            print("BEFORE:", before.data)
        result = route(adapter, name)
        m = await measure(adapter, t)
        print(f"ROUTE {name}: {result} flat={m['flat']} want 76.5")
        await t["close_model"]({"save": False})


if __name__ == "__main__":
    asyncio.run(main())
