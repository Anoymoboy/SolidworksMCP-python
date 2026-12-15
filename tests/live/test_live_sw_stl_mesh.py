"""Compare coarse and fine STL meshes on a block and a curved solid."""

import math

import pytest
from fastmcp import FastMCP

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.export import register_export_tools
from tests.live.evidence import evidence
from tests.live.test_live_sw_configurations import _block, _call, _tools
from tests.live.test_live_sw_static_simulation import _part_template


async def _export_tool(adapter):
    tools = await _tools(adapter)
    mcp = FastMCP("stl-mesh-live")
    await register_export_tools(mcp, adapter, {})
    tools.update({t.name: t.fn for t in await mcp.list_tools()})
    return tools["export_stl"]


async def _meshes(export, tmp_path, expected):
    results = []
    for quality in ("coarse", "fine"):
        path = tmp_path / f"{quality}.stl"
        result = await _call(
            export, {"file_path": str(path), "quality": quality}, quality
        )
        assert result["status"] == "success", result
        mesh = result["export"]
        assert path.stat().st_size == 84 + 50 * mesh["triangles"]
        assert mesh["triangles"] > 0
        assert mesh["model_volume_mm3"] == pytest.approx(expected, rel=0.001)
        results.append(mesh)
    evidence(
        "triangle counts",
        {q: r["triangles"] for q, r in zip(("coarse", "fine"), results, strict=True)},
    )
    return results


@pytest.mark.asyncio
async def test_block(scratch, tmp_path):
    adapter = scratch.adapter
    export = await _export_tool(adapter)
    await _block(adapter)
    bad = tmp_path / "invalid.stl"
    refused = await _call(
        export, {"file_path": str(bad), "quality": "custom"}, "missing tolerances"
    )
    assert refused["error_type"] == "invalid_input", refused
    assert not bad.exists()
    coarse, fine = await _meshes(export, tmp_path, 24000)
    for mesh in (coarse, fine):
        assert mesh["stl_volume_mm3"] == pytest.approx(24000, rel=0.001)
        assert mesh["volume_error_pct"] < 0.1
    # A flat-sided box is 12 triangles at any quality.
    assert fine["triangles"] == coarse["triangles"] == 12, (coarse, fine)


@pytest.mark.asyncio
async def test_cylinder(scratch, tmp_path):
    adapter = scratch.adapter
    export = await _export_tool(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_circle(0, 0, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=30))
    assert made.is_success, made.error
    coarse, fine = await _meshes(export, tmp_path, math.pi * 20**2 * 30)
    assert fine["triangles"] > coarse["triangles"]
    assert coarse["volume_error_pct"] > fine["volume_error_pct"]
    assert fine["volume_error_pct"] < 0.3  # 0.195% measured live
