r"""Importing STEP and IGES files (add-model-import), on real SolidWorks.

A 60 x 40 x 10 mm block (24 000 mm³) is built with the adapter's own tools,
exported to STEP and to IGES, and closed. `import_model` then opens each
file through MCP as an agent would call it, and the reply is checked against
the block: a part with one solid body of 24 000 mm³ (0.1 %) and a 60 x 40 x
10 mm box. The STEP import is saved as a SOLIDWORKS part; a `save_as` of the
wrong kind is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_model_import.py::test_step_and_iges_round_trips

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import os
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.file_management import register_file_management_tools

    mcp = FastMCP("model-import-live")
    await register_file_management_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


async def _exported_block(scratch: Any, tmp_path: Any) -> list[str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    files = []
    for ext, fmt in (("step", "step"), ("igs", "iges")):
        path = str(tmp_path / f"import_block.{ext}")
        made = await adapter.export_file(path, fmt)
        assert made.is_success and os.path.isfile(path), made.error
        files.append(path)
    assert (await adapter.close_model(False)).is_success
    scratch.written_files.extend(files)
    return files


def _check(reply: dict[str, Any]) -> None:
    data = reply["data"]
    assert data["document_type"] == "part" and data["solid_body_count"] == 1
    assert data["volume_mm3"] == pytest.approx(24000.0, rel=0.001)
    assert sorted(data["bounding_box_mm"]) == [
        pytest.approx(10.0, abs=0.01),
        pytest.approx(40.0, abs=0.01),
        pytest.approx(60.0, abs=0.01),
    ]


@pytest.mark.asyncio
async def test_step_and_iges_round_trips(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    step, iges = await _exported_block(scratch, tmp_path)
    target = str(tmp_path / "imported_block.sldprt")
    scratch.written_files.append(target)

    from_step = await _call(
        tools["import_model"], {"file_path": step, "save_as": target}, "import STEP"
    )
    assert from_step["status"] == "success", from_step
    _check(from_step)
    assert from_step["data"]["saved_as"] == target and os.path.isfile(target)
    assert (await adapter.close_model(False)).is_success

    from_iges = await _call(tools["import_model"], {"file_path": iges}, "import IGES")
    assert from_iges["status"] == "success", from_iges
    assert from_iges["data"]["format"] == "IGES"
    _check(from_iges)
    assert (await adapter.close_model(False)).is_success

    wrong = await _call(
        tools["import_model"],
        {"file_path": step, "save_as": str(tmp_path / "wrong.sldasm")},
        "import STEP saved as an assembly",
    )
    assert wrong["status"] == "error" and wrong["error_type"] == "invalid_input"


def _dxf_text() -> str:
    """A DXF R12 of a 60 x 40 mm rectangle and an r 5 mm circle, in mm."""

    def line(x1: float, y1: float, x2: float, y2: float) -> str:
        return f"0\nLINE\n8\n0\n10\n{x1}\n20\n{y1}\n30\n0\n11\n{x2}\n21\n{y2}\n31\n0\n"

    body = (
        line(0, 0, 60, 0)
        + line(60, 0, 60, 40)
        + line(60, 40, 0, 40)
        + line(0, 40, 0, 0)
        + "0\nCIRCLE\n8\n0\n10\n30\n20\n20\n30\n0\n40\n5\n"
    )
    head = "0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n"
    end = "E" + "OF"
    return head + "0\nSECTION\n2\nENTITIES\n" + body + "0\nENDSEC\n0\n" + end + "\n"


@pytest.mark.asyncio
async def test_a_dxf_into_a_part_sketch(scratch, tmp_path):
    """The DXF imports as a sketch of 4 lines and 1 circle, 60 x 40 mm.

    Read in inches, the same file is 25.4 times larger (1 524 x 1 016 mm). The
    mm import is saved and extruded 10 mm: 60 x 40 x 10 less the r 5 hole is
    24 000 - 785.4 = 23 214.6 mm^3.
    """
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    path = tmp_path / "plate.dxf"
    path.write_text(_dxf_text(), newline="\r\n")
    saved = str(tmp_path / "plate_from_dxf.SLDPRT")
    scratch.written_files.append(saved)

    inches = await tools["import_dxf"]({"file_path": str(path), "unit": "in"})
    evidence("import in inches", inches)
    assert inches["status"] == "success", inches
    assert inches["data"]["size_mm"] == pytest.approx([1524.0, 1016.0])
    close = adapter.swApp.CloseDoc
    adapter._attempt(lambda: close(inches["data"]["title"]))
    made = await tools["import_dxf"]({"file_path": str(path), "save_as": saved})
    evidence("import in mm", made)
    assert made["status"] == "success", made
    data = made["data"]
    assert data["segments"] == {"line": 4, "arc": 1}
    assert data["size_mm"] == pytest.approx([60.0, 40.0])
    assert os.path.isfile(saved)

    extruded = await adapter.create_extrusion(ExtrusionParameters(depth=10))
    assert extruded.is_success, extruded.error
    mass = await adapter.get_mass_properties()
    evidence("extruded volume", mass.data)
    assert mass.data.volume == pytest.approx(23214.6, rel=0.001)
