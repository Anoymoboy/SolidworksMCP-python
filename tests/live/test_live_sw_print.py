r"""Print a drawing without dialogs (add-print), on real SolidWorks.

A 60 x 40 x 10 mm plate goes into a drawing with a front view and a second
sheet. `print_document` goes through MCP as an agent would call it, always
to the local "Microsoft Print to PDF" printer with an output file, so
nothing reaches paper:

- all sheets: a 2-page PDF;
- sheet 1, two copies: a 2-page PDF;
- an unknown printer is refused with the installed ones; the PDF printer
  without an output file is refused (it would stop to ask where to save).

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_print.py::test_the_plate_drawing_to_pdf

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.test_live_sw_component_mass import _part
from tests.live.test_live_sw_surface_finish import _call

PDF = "Microsoft Print to PDF"


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.export import register_export_tools

    mcp = FastMCP("print-live")
    await register_export_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


@pytest.mark.asyncio
async def test_the_plate_drawing_to_pdf(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    plate = str(tmp_path / "print_plate.SLDPRT")
    await _part(scratch, plate, 60, 40, 10)
    assert (await adapter.create_drawing()).is_success
    placed = await adapter.create_drawing_view(
        {
            "model_path": plate,
            "orientation": "front",
            "position_x": 120,
            "position_y": 150,
        }
    )
    assert placed.is_success, placed.error
    assert (await adapter.add_sheet()).is_success
    every = str(tmp_path / "all_sheets.pdf")
    first = str(tmp_path / "sheet1_x2.pdf")
    scratch.written_files.extend([every, first])

    whole = await _call(
        tools["print_document"],
        {"printer": PDF, "sheets": "all", "output_file": every},
        "all sheets to PDF",
    )
    twice = await _call(
        tools["print_document"],
        {"printer": PDF, "sheets": [1, 1], "copies": 2, "output_file": first},
        "sheet 1, two copies",
    )
    unknown = await _call(
        tools["print_document"],
        {"printer": "No Such Plotter", "output_file": every},
        "an unknown printer",
    )
    asks = await _call(tools["print_document"], {"printer": PDF}, "no output file")

    assert whole["status"] == "success", whole
    assert whole["data"]["sheets"] == [1, 2] and whole["data"]["pages"] == 2
    assert twice["data"]["pages"] == 2 and twice["data"]["copies"] == 2
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
    assert PDF in unknown["message"]
    assert asks["status"] == "error" and asks["error_type"] == "invalid_input"
