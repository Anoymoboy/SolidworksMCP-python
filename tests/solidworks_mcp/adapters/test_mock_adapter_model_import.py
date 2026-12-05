"""Mock-adapter parity for importing neutral CAD files."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_import(tmp_path: Any) -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    step = tmp_path / "bracket.stp"
    step.write_text("ISO-10303-21;")

    plain = await adapter.import_model(str(step))
    saved = await adapter.import_model(str(step), str(tmp_path / "bracket.sldprt"))
    wrong = await adapter.import_model(str(step), str(tmp_path / "bracket.sldasm"))
    missing = await adapter.import_model(str(tmp_path / "gone.igs"))
    other = await adapter.import_model(str(tmp_path / "plan.dxf"))

    assert plain.data["document_type"] == "part" and plain.data["format"] == "STEP"
    assert plain.data["volume_mm3"] == 24000.0 and plain.data["solid_body_count"] == 1
    assert saved.data["saved_as"].endswith("bracket.sldprt")
    assert "imported as a part, so save_as needs .sldprt" in (wrong.error or "")
    assert "No file to import at" in (missing.error or "")
    assert "is not a file import_model reads" in (other.error or "")
