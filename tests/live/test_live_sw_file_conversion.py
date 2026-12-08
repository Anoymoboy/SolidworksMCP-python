r"""Converting files on disk (add-file-conversion), on real SolidWorks.

Two blocks are saved and closed: conv_block 40 x 30 x 20 mm and conv_plate
30 x 30 x 10 mm. An unsaved part stays active throughout. Through MCP as an
agent would call them:

- convert_file_format conv_block -> step: an ISO-10303-21 file beside it; the
  block is closed again and the unsaved part is still the active document;
- convert_file_format conv_block -> parasolid with a named target;
- conv_plate opened first, then converted to step: it stays open;
- batch_export the folder -> stl: two files whose binary STL bounding boxes
  measure 40 x 30 x 20 and 30 x 30 x 10 mm;
- pdf for a part is invalid_input, a missing file is not_found.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_file_conversion.py::test_convert_and_batch_export

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import os
import struct
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_component_mass import _part
from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.export import register_export_tools
    from solidworks_mcp.tools.file_management import register_file_management_tools

    mcp = FastMCP("file-conversion-live")
    await register_file_management_tools(mcp, adapter, {})
    await register_export_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


def _stl_size_mm(path: str) -> list[float]:
    """The bounding box of a binary STL, sorted largest first."""
    with open(path, "rb") as handle:
        data = handle.read()
    (count,) = struct.unpack_from("<I", data, 80)
    points = [
        struct.unpack_from("<3f", data, 84 + i * 50 + 12 + k * 12)
        for i in range(count)
        for k in range(3)
    ]
    spans = [max(p[a] for p in points) - min(p[a] for p in points) for a in range(3)]
    unit = 1000.0 if max(spans) < 1.0 else 1.0
    return sorted((round(s * unit, 3) for s in spans), reverse=True)


async def _open_titles(adapter: Any) -> tuple[list[str], str | None]:
    listed = await adapter.list_open_documents()
    docs = listed.data or []
    active = next((d["title"] for d in docs if d.get("is_active")), None)
    return [str(d.get("path") or "").lower() for d in docs], active


@pytest.mark.asyncio
async def test_convert_and_batch_export(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    src = tmp_path / "src"
    src.mkdir()
    block = str(src / "conv_block.SLDPRT")
    plate = str(src / "conv_plate.SLDPRT")
    await _part(scratch, block, 40, 30, 20)
    await _part(scratch, plate, 30, 30, 10)
    for title in ("conv_block", "conv_plate"):
        adapter._attempt(lambda t=title: adapter.swApp.CloseDoc(t))
    assert (await adapter.create_part(template=_part_template())).is_success
    _paths, unsaved = await _open_titles(adapter)

    step = await _call(
        tools["convert_file_format"],
        {"source_file": block, "target_format": "step"},
        "block to step",
    )
    paths, active = await _open_titles(adapter)
    evidence("after step", {"open": paths, "active": active})
    xt = await _call(
        tools["convert_file_format"],
        {
            "source_file": block,
            "target_format": "parasolid",
            "target_file": str(tmp_path / "named" / "block.x_t"),
        },
        "block to parasolid",
    )
    assert (await adapter.open_model(plate)).is_success
    kept = await _call(
        tools["convert_file_format"],
        {"source_file": plate, "target_format": "step"},
        "open plate to step",
    )
    plate_still_open = plate.lower() in (await _open_titles(adapter))[0]
    batch = await _call(
        tools["batch_export"],
        {
            "source_directory": str(src),
            "output_directory": str(tmp_path / "stl"),
            "format_type": "stl",
        },
        "batch to stl",
    )
    sizes = {
        os.path.basename(e["target_file"]): _stl_size_mm(e["target_file"])
        for e in batch["data"]["exported"]
    }
    evidence("stl bounding boxes (mm)", sizes)
    wrong = await _call(
        tools["convert_file_format"],
        {"source_file": block, "target_format": "pdf"},
        "pdf for a part",
    )
    missing = await _call(
        tools["convert_file_format"],
        {"source_file": str(src / "none.SLDPRT"), "target_format": "step"},
        "missing file",
    )
    for path in (
        step["data"]["target_file"],
        xt["data"]["target_file"],
        kept["data"]["target_file"],
        *[e["target_file"] for e in batch["data"]["exported"]],
    ):
        scratch.written_files.append(path)

    assert step["status"] == "success", step
    with open(step["data"]["target_file"], "rb") as handle:
        assert handle.read(12) == b"ISO-10303-21"
    assert step["data"]["was_open"] is False
    assert block.lower() not in paths
    assert active == unsaved
    assert xt["status"] == "success", xt
    assert xt["data"]["target_file"] == str(tmp_path / "named" / "block.x_t")
    assert xt["data"]["size_bytes"] > 0
    assert kept["data"]["was_open"] is True and plate_still_open
    assert batch["data"]["counts"] == {
        "matched": 2,
        "exported": 2,
        "skipped": 0,
        "failed": 0,
    }
    assert sizes["conv_block.stl"] == pytest.approx([40, 30, 20], abs=1e-3)
    assert sizes["conv_plate.stl"] == pytest.approx([30, 30, 10], abs=1e-3)
    assert wrong["error_type"] == "invalid_input"
    assert missing["error_type"] == "not_found"
