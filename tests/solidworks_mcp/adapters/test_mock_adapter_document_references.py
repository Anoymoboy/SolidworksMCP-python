"""Mock-adapter parity for document references."""

from __future__ import annotations

from pathlib import Path

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_references(tmp_path: Path) -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    asm, plate = tmp_path / "asm.SLDASM", tmp_path / "plate.SLDPRT"
    asm.write_text("x")
    plate.write_text("x")
    block = str(tmp_path / "block.SLDPRT")
    adapter._mock_references[str(asm)] = [block]

    listed = await adapter.list_references(str(asm))
    fixed = await adapter.replace_reference(str(asm), block, str(plate))
    again = await adapter.replace_reference(str(asm), block, str(plate))
    bad = await adapter.list_references("asm.SLDASM")
    gone = await adapter.list_references(str(tmp_path / "x.SLDASM"))
    wrong = await adapter.replace_reference(str(asm), block, str(tmp_path / "x.SLDPRT"))

    assert listed.data["missing"] == [block]
    assert fixed.data["references"][0]["name"] == "plate" and not fixed.data["missing"]
    assert "does not reference" in (again.error or "")
    assert "must be an absolute path" in (bad.error or "")
    assert "does not exist" in (gone.error or "")
    assert "does not exist" in (wrong.error or "")
