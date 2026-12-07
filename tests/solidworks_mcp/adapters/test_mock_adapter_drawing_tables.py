"""Mock-adapter parity for scaling, sheet order and general tables."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter
from tests.solidworks_mcp.adapters.test_mock_adapter_drawing_views import _drawing


@pytest.mark.asyncio
async def test_sheets_and_tables() -> None:
    adapter = await _drawing()
    await adapter.add_sheet()

    renamed = await adapter.rename_sheet("Sheet1", "Front")
    dup = await adapter.rename_sheet("Sheet2", "front")
    bad = await adapter.rename_sheet("Sheet2", "")
    missing = await adapter.rename_sheet("Nope", "X")
    order = await adapter.reorder_sheets(["Sheet2", "front"])
    short = await adapter.reorder_sheets(["Sheet2"])
    empty = await adapter.reorder_sheets([])
    unknown = await adapter.reorder_sheets(["Sheet2", "Nope"])
    table = await adapter.add_general_table([["Item", "Qty"], ["Bolt", 4]], [30, 250])
    bad_table = await adapter.add_general_table([["a"], ["b", "c"]], [30, 250])

    assert renamed.data["name"] == "Front"
    assert renamed.data["sheets"][0]["views"] == ["Drawing View1"]
    assert "already has a sheet named" in (dup.error or "")
    assert bad.error and missing.error
    assert [s["name"] for s in order.data["sheets"]] == ["Sheet2", "Front"]
    assert "every sheet once" in (short.error or "")
    assert "order must list" in (empty.error or "") and unknown.error
    assert table.data["cells"] == [["Item", "Qty"], ["Bolt", "4"]]
    assert "same number of cells" in (bad_table.error or "")


@pytest.mark.asyncio
async def test_scale_and_document_checks() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    nothing = await adapter.scale_body(2)
    await adapter.create_part()
    scaled = await adapter.scale_body([1, 2, 3])
    bad = await adapter.scale_body(0)
    no_sheets = await adapter.rename_sheet("Sheet1", "A")
    no_order = await adapter.reorder_sheets(["Sheet1"])
    no_table = await adapter.add_general_table([["a"]], [0, 0])
    await adapter.create_assembly()
    assembly = await adapter.scale_body(2)

    assert nothing.error == "No active model"
    assert scaled.data["volume_after_mm3"] == 144000.0
    assert "factor must be" in (bad.error or "")
    assert no_sheets.error and no_order.error and no_table.error
    assert assembly.error == "scale_body works on a part."
