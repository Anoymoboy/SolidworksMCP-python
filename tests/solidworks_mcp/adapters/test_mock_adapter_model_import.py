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


@pytest.mark.asyncio
async def test_dxf_import(tmp_path: Any) -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    dxf = tmp_path / "plate.dxf"
    dxf.write_text("0\nSECTION\n")

    plain = await adapter.import_dxf(str(dxf))
    inches = await adapter.import_dxf(str(dxf), "in", str(tmp_path / "plate.sldprt"))
    missing = await adapter.import_dxf(str(tmp_path / "gone.dwg"))
    wrong = await adapter.import_dxf(str(tmp_path / "plate.step"))

    assert plain.data["sketch"] == "Model" and plain.data["size_mm"] == [60.0, 40.0]
    assert inches.data["size_mm"] == [1524.0, 1016.0]
    assert inches.data["saved_as"].endswith("plate.sldprt")
    assert "No file to import" in (missing.error or "")
    assert "is not a DXF or DWG file" in (wrong.error or "")


@pytest.mark.asyncio
async def test_keep_bodies(tmp_path):
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    step = tmp_path / "vendor.step"
    step.touch()
    adapter._mock_neutral_files[str(step)] = {"A": 100.0, "B": 200.0, "Sheet": None}
    result = await adapter.import_model(str(step), bodies=[2, "Sheet"])
    assert result.data["solid_bodies"] == result.data["surface_bodies"] == 1
    assert result.data["volume_mm3"] == 200
    assert not (await adapter.validate_export(str(step))).data["matches"]
    assert not (await adapter.import_model(str(step), bodies=[4])).is_success
