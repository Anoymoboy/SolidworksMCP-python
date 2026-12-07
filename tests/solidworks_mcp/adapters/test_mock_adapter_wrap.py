"""Mock-adapter parity for wrapping a sketch onto a face."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _part(sketch: bool = True) -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    if sketch:
        await adapter.create_sketch("Top")
        await adapter.add_rectangle(-5, -35, 5, -25)
        await adapter.exit_sketch()
    return adapter


@pytest.mark.asyncio
async def test_wrap() -> None:
    adapter = await _part()

    emboss = await adapter.add_wrap([0, 20, 30], "emboss", 2)
    deboss = await adapter.add_wrap([0, 20, 30], "deboss", 1)
    scribe = await adapter.add_wrap("face-1", "scribe")

    assert emboss.data["change"]["volume_delta_mm3"] == 40.0
    assert emboss.data["name"] == "Wrap1"
    assert deboss.data["change"]["volume_delta_mm3"] == -20.0
    assert scribe.data["faces_after"] == scribe.data["faces_before"] + 1
    assert "change" not in scribe.data


@pytest.mark.asyncio
async def test_wrap_refusals() -> None:
    adapter = await _part()
    bare = await _part(sketch=False)
    assembly = MockSolidWorksAdapter({})
    await assembly.connect()
    await assembly.create_assembly()

    bad = await adapter.add_wrap("face-1", "engrave")
    unknown = await adapter.add_wrap("face-1", sketch="Sketch9")
    none = await bare.add_wrap("face-1")
    wrong_doc = await assembly.add_wrap("face-1")

    assert "kind must be 'emboss'" in (bad.error or "")
    assert "No sketch 'Sketch9' to wrap" in (unknown.error or "")
    assert "There is no sketch to wrap" in (none.error or "")
    assert "add_wrap needs an active part document" in (wrong_doc.error or "")
