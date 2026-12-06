"""Mock-adapter parity for printing."""

from __future__ import annotations

from pathlib import Path

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_printing(tmp_path: Path) -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    out = str(tmp_path / "a.pdf")
    nothing_open = await adapter.print_document(output_file=out)
    await adapter.create_drawing()

    pdf = await adapter.print_document(sheets=[1, 2], copies=2, output_file=out)
    one = await adapter.print_document(output_file=out)
    asks = await adapter.print_document()
    unknown = await adapter.print_document("Plotter", output_file=out)

    assert nothing_open.error == "No active model"
    assert pdf.data["pages"] == 4 and pdf.data["sheets"] == [1, 2]
    assert one.data["pages"] == 1
    assert "give output_file" in (asks.error or "")
    assert "No printer named 'Plotter'" in (unknown.error or "")
