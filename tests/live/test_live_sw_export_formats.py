r"""Parasolid and 3MF export (add-export-formats), on real SolidWorks.

A 60 x 40 x 10 mm block (24 000 mm³) is built with the adapter's own tools
and exported through MCP as an agent would:

- `export_parasolid` to .x_t (text) and .x_b (binary); each is imported back
  with `import_model` as one body of 24 000 mm³ (0.1 %);
- `export_3mf`: the reply reads the mesh back in millimetres, 12 triangles
  and a 60 x 40 x 10 mm box; a .stl path is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_export_formats.py::test_parasolid_and_3mf

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.export import register_export_tools
    from solidworks_mcp.tools.file_management import register_file_management_tools

    mcp = FastMCP("export-formats-live")
    await register_export_tools(mcp, adapter, {})
    await register_file_management_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_parasolid_and_3mf(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    files = {ext: str(tmp_path / f"block.{ext}") for ext in ("x_t", "x_b", "3mf")}
    scratch.written_files.extend(files.values())

    text = await _call(
        tools["export_parasolid"], {"file_path": files["x_t"]}, "export .x_t"
    )
    binary = await _call(
        tools["export_parasolid"], {"file_path": files["x_b"]}, "export .x_b"
    )
    mesh = await _call(tools["export_3mf"], {"file_path": files["3mf"]}, "export .3mf")
    wrong = await _call(
        tools["export_3mf"],
        {"file_path": str(tmp_path / "block.stl")},
        "export_3mf to .stl",
    )

    assert text["status"] == "success" and text["data"]["encoding"] == "text", text
    assert binary["status"] == "success" and binary["data"]["encoding"] == "binary", (
        binary
    )
    assert mesh["status"] == "success", mesh
    assert mesh["data"]["unit"] == "millimeter" and mesh["data"]["triangles"] == 12
    assert mesh["data"]["bounding_box_mm"] == [
        pytest.approx(60.0),
        pytest.approx(40.0),
        pytest.approx(10.0),
    ]
    assert wrong["status"] == "error" and wrong["error_type"] == "invalid_input"

    assert (await adapter.close_model(False)).is_success
    for ext in ("x_t", "x_b"):
        back = await _call(
            tools["import_model"], {"file_path": files[ext]}, f"import {ext}"
        )
        assert back["status"] == "success", back
        assert back["data"]["solid_body_count"] == 1
        assert back["data"]["volume_mm3"] == pytest.approx(24000.0, rel=0.001)
        assert (await adapter.close_model(False)).is_success


@pytest.mark.asyncio
async def test_sat_amf_ifc_vda(scratch, tmp_path):
    """The 60 x 40 x 10 mm block to ACIS, AMF, IFC and VDA-FS, each read back.

    Hand: the AMF mesh is the block, 60 x 40 x 10 mm in millimetres (8
    vertices, 12 triangles); ACIS 33 (SOLIDWORKS 2025), IFC2X3, VDA-FS 2.0.
    """
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    files = {
        ext: str(tmp_path / f"block.{ext}") for ext in ("sat", "amf", "ifc", "vda")
    }
    scratch.written_files.extend(files.values())

    tool_for = {
        "sat": tools["export_sat"],
        "amf": tools["export_amf"],
        "ifc": tools["export_ifc"],
        "vda": tools["export_vda"],
    }
    got = {
        ext: await _call(tool_for[ext], {"file_path": path}, f"export .{ext}")
        for ext, path in files.items()
    }

    assert all(r["status"] == "success" for r in got.values()), got
    assert got["sat"]["data"]["acis_version"].startswith("33")
    amf = got["amf"]["data"]
    assert amf["unit"] == "millimeter" and amf["triangles"] == 12
    assert amf["bounding_box_mm"] == pytest.approx([60.0, 40.0, 10.0])
    assert got["ifc"]["data"]["schema"] == "IFC2X3"
    assert got["vda"]["data"]["vda_version"] == "2.0"
