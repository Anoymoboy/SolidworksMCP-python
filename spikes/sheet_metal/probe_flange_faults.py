"""Probe: the edge flange faults the sheet metal benchmark run exposed (2026-11-11).

On the 60 x 40 x 2 mm plate (R2) this checks, through the tools:

1. one feature over both long edges, inner virtual sharp: the flanges should
   rise 17 mm (15 + t), as a single flange does;
2. a 45 degree flange: what ``IEdgeFlangeFeatureData`` holds after
   ``InsertSheetMetalEdgeFlange2`` (``OffsetType``, ``OffsetDimType``,
   ``OffsetDistance``) and which writes SOLIDWORKS accepts;
3. a flange call that fails on its second edge: what it leaves behind;
4. mass properties on a part rolled back before its base flange.

Run from the repo root with SolidWorks open and idle::

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_flange_faults.py
"""

from __future__ import annotations

import asyncio
import math

from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.tools import register_tools


async def plate(adapter, t) -> None:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert (await adapter.add_rectangle(-30, -20, 30, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await t["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert base["status"] == "success", base


async def size(t) -> list[float]:
    return (await t["verify_model"]({}))["measured"]["bounding_box_mm"]["size"]


def tree(adapter) -> list[str]:
    def _names():
        return [f"{f.Name}:{adapter._sm_type(f)}" for f in adapter._sm_top_features()]

    return adapter._handle_com_operation("tree", _names).data


def definition(adapter, name: str) -> dict:
    def _read():
        model = adapter.currentModel
        feature = sm._flag(model, "FeatureByName").FeatureByName(name)
        data = sm._flag(feature, "GetDefinition").GetDefinition()
        return {
            k: getattr(data, k)
            for k in ("OffsetType", "OffsetDimType", "OffsetDistance", "BendAngle")
        }

    return adapter._handle_com_operation("read", _read).data


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    mcp = FastMCP("probe")
    await register_tools(mcp, adapter, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}

    print("== 1. one feature, inner virtual sharp ==")
    for one in (False, True):
        await plate(adapter, t)
        r = await t["add_edge_flange"](
            {
                "edge_points_mm": [[0, 20, 0], [0, -20, 0]],
                "length_mm": 15,
                "length_reference": "inner_virtual_sharp",
                "one_feature": one,
            }
        )
        print(f"one_feature={one}:", r["status"], r.get("message"))
        if r["status"] == "success":
            print(
                "  size", await size(t), definition(adapter, r["data"]["features"][0])
            )
        await t["close_model"]({"save": False})

    print("== 2. 45 degree flange ==")
    original = sm.SolidWorksSheetMetalMixin._sm_edge_flange_feature
    for angle in (45.0, 135.0):
        await plate(adapter, t)
        r = await t["add_edge_flange"](
            {"edge_points_mm": [[0, 20, 0]], "length_mm": 15, "angle_deg": angle}
        )
        print(f"angle {angle}:", r["status"], r.get("message"))
        print("  tree", tree(adapter))
        name = "Edge-Flange1"
        print("  data", definition(adapter, name), "size", await size(t))

        # Which writes does SOLIDWORKS take on this flange?
        def _try(name=name):
            model = adapter.currentModel
            feature = sm._flag(model, "FeatureByName").FeatureByName(name)
            if feature is None:
                return "no feature"
            sm._flag(feature, "GetDefinition", "ModifyDefinition")
            out = {}
            for label, writes in (
                ("distance", {"OffsetDistance": 0.015}),
                ("type+distance", {"OffsetType": 1, "OffsetDistance": 0.015}),
                ("dimtype+distance", {"OffsetDimType": 1, "OffsetDistance": 0.015}),
            ):
                data = sm._flag(feature.GetDefinition(), "AccessSelections")
                try:
                    for key, value in writes.items():
                        setattr(data, key, value)
                    ok = feature.ModifyDefinition(data, model, sm._null_callout())
                    out[label] = f"modify {ok}"
                except Exception as exc:  # noqa: BLE001 - probe
                    out[label] = f"{type(exc).__name__}: {exc}"
            return out

        print("  writes", adapter._handle_com_operation("try", _try).data or "")
        print("  after", definition(adapter, name), "size", await size(t))
        await t["close_model"]({"save": False})
    sm.SolidWorksSheetMetalMixin._sm_edge_flange_feature = original

    print("== 3. failure on the second edge ==")
    await plate(adapter, t)
    before = tree(adapter)
    r = await t["add_edge_flange"](
        {"edge_points_mm": [[0, 20, 0], [0, 20, 0]], "length_mm": 15}
    )
    print("same edge twice:", r["status"], r.get("message"))
    print("  before", before)
    print("  after ", tree(adapter))
    await t["close_model"]({"save": False})

    print("== 4. mass properties rolled back ==")
    await plate(adapter, t)

    def _rollback():
        fm = sm._flag(adapter.currentModel.FeatureManager, "EditRollback")
        return fm.EditRollback(3, "Base-Flange1")

    print("rollback", adapter._handle_com_operation("rb", _rollback).data)
    r = await t["get_mass_properties"]()
    print("mass:", r["status"], r.get("error_type"), r.get("message"))
    print("  hint", r.get("hint"))

    def _forward():
        fm = sm._flag(adapter.currentModel.FeatureManager, "EditRollback")
        return fm.EditRollback(1, "")

    print("forward", adapter._handle_com_operation("fw", _forward).data)
    r = await t["get_mass_properties"]()
    print("mass after:", r["status"], (r.get("mass_properties") or {}).get("volume"))
    await t["close_model"]({"save": False})
    print("angle check", math.degrees(math.pi / 4))


if __name__ == "__main__":
    asyncio.run(main())
