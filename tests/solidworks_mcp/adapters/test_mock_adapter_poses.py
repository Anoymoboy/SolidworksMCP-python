"""Mock-adapter parity for checking an assembly's saved poses."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _assembly(path: str) -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    adapter._current_model.path = path
    await adapter.insert_component("C:/parts/block.SLDPRT")
    return adapter


@pytest.mark.asyncio
async def test_saved_poses() -> None:
    adapter = await _assembly("C:/work/arm.SLDASM")
    await adapter.add_configuration("PoseB")
    unsaved = await (await _assembly("")).verify_configuration_poses()

    checked = await adapter.verify_configuration_poses(0.5)
    bad = await adapter.verify_configuration_poses(-1)
    part = MockSolidWorksAdapter({})
    await part.connect()
    await part.create_part()
    on_part = await part.verify_configuration_poses()

    assert "never been saved" in (unsaved.error or "")
    data = checked.data
    assert data["all_match"] is True and data["changed"] == {}
    assert data["configurations"] == ["Default", "PoseB"]
    assert data["file"] == "C:/work/arm.SLDASM" and data["tolerance_mm"] == 0.5
    assert data["poses"]["PoseB"]["component-1"]["origin_mm"] == [-20.0, -15.0, -10.0]
    assert "tolerance_mm must be a positive" in (bad.error or "")
    assert "assembly" in (on_part.error or "").lower()
