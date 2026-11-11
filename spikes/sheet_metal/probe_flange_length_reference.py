"""Probe: does add_edge_flange's length_reference change the flange?

On the 60 x 40 x 2 mm plate (R2) a 15 mm, 90 degree flange on the y = +20
edge should reach 15 mm from the plate's outer face measured to the outer
virtual sharp, 17 mm to the inner virtual sharp (+ t) and 19 mm to the bend
tangent (+ r + t). For each reference this builds the flange through the
tool, finds the flange tip, and reads the feature's OffsetDimType and
OffsetDistance; then it rewrites OffsetDimType through ModifyDefinition and
measures again.

Run from the repo root with SolidWorks open and idle::

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\probe_flange_length_reference.py
"""

from __future__ import annotations

import asyncio

from fastmcp import FastMCP

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker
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


def tip_height(adapter) -> float | None:
    """Highest z (mm) of any edge vertex: where the flange tip ends."""
    picker = _BodyEntityPicker(adapter)
    top = None
    for edge in picker.entities("GetEdges"):
        for getter in ("GetStartVertex", "GetEndVertex"):
            vertex = getattr(sm._flag(edge, getter), getter)()
            if vertex is None:
                continue
            z = list(sm._flag(vertex, "GetPoint").GetPoint())[2] * 1000
            top = z if top is None else max(top, z)
    return None if top is None else round(top, 3)


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    mcp = FastMCP("probe")
    await register_tools(mcp, adapter, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}

    # (label, reference at creation, reference rewritten afterwards, edges, one_feature)
    variants = [
        ("outer", "outer_virtual_sharp", "outer_virtual_sharp", [[0, 20, 0]], False),
        ("inner", "inner_virtual_sharp", "inner_virtual_sharp", [[0, 20, 0]], False),
        (
            "tangent via rewrite",
            "outer_virtual_sharp",
            "tangent_bend",
            [[0, 20, 0]],
            False,
        ),
        (
            "inner, one feature, 2 edges",
            "inner_virtual_sharp",
            "inner_virtual_sharp",
            [[0, 20, 0], [0, -20, 0]],
            True,
        ),
    ]
    for label, reference, rewrite, edges, one in variants:
        await plate(adapter, t)
        flange = await t["add_edge_flange"](
            {
                "edge_points_mm": edges,
                "length_mm": 15,
                "length_reference": reference,
                "one_feature": one,
            }
        )
        if flange["status"] != "success":
            print(f"{label}: ERROR {flange['message']}")
            await t["close_model"]({"save": False})
            continue

        def read(_ref=rewrite, _name=flange["data"]["features"][0]) -> dict:
            model = adapter.currentModel
            feature = sm._flag(model, "FeatureByName").FeatureByName(_name)
            data = sm._flag(feature, "GetDefinition").GetDefinition()
            out = {
                "tip_z_mm": tip_height(adapter),
                "OffsetDimType": data.OffsetDimType,
                "OffsetDistance_mm": round(data.OffsetDistance * 1000, 3),
                "OffsetType": data.OffsetType,
            }
            # Rewrite the reference and distance, then measure again.
            data.OffsetDimType = sm.FLANGE_LENGTH_REFERENCES[_ref]
            data.OffsetDistance = 0.015
            sm._flag(feature, "ModifyDefinition")
            out["modify_ok"] = feature.ModifyDefinition(data, model, sm._null_callout())
            sm._flag(model, "ForceRebuild3").ForceRebuild3(True)
            out["tip_z_after_rewrite_mm"] = tip_height(adapter)
            return out

        r = adapter._handle_com_operation("read", read)
        print(f"{label}: {r.data or r.error}")
        await t["close_model"]({"save": False})


if __name__ == "__main__":
    asyncio.run(main())
