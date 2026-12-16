"""Synthetic volume changes for a mock mold."""

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_mock_cavity() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    cut = adapter.create_mold_cavity
    mold = "component-1"
    cores = ["component-2", "component-3"]
    assert (await cut(mold, cores)).error
    await adapter.create_assembly()
    for path in ["block", "a", "b"]:
        await adapter.insert_component(path + ".SLDPRT")
    assert (await cut(mold, ["missing"])).error
    assert (await cut(mold, [mold])).error
    assert (await cut(mold, cores, 200)).error
    first = (await cut(mold, cores, 10)).data
    assert first["removed_mm3"] == pytest.approx(2662)
    second = (await cut(mold, cores)).data
    assert second["volume_before_mm3"] == first["volume_after_mm3"]
    assert second["feature"] == "Cavity2"
