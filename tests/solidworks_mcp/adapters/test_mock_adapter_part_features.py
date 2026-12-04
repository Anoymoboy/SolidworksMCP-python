"""Mock-adapter parity for shell, draft and rib (add-part-features)."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _block() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    await adapter.create_sketch("Front")
    await adapter.add_rectangle(0, 0, 10, 10)
    await adapter.exit_sketch()
    await adapter.create_extrusion(ExtrusionParameters(depth=10))
    return adapter


@pytest.mark.asyncio
async def test_mock_shell() -> None:
    adapter = await _block()

    open_top = await adapter.add_shell(["mock:0"], 1)
    closed = await adapter.add_shell([], 1)
    outward = await adapter.add_shell(["mock:0"], 1, outward=True)
    thick = await adapter.add_shell([], 5)
    off = await adapter.add_shell([[50.0, 50.0, 50.0]], 1)
    bad = await adapter.add_shell([], -1)

    assert open_top.data["name"] == "Shell1"
    assert open_top.data["change"]["volume_after_mm3"] == 1000 - 8 * 8 * 9
    assert closed.data["change"]["volume_after_mm3"] == 1000 - 8**3
    assert outward.data["change"]["volume_after_mm3"] == 12 * 12 * 11 - 1000
    assert "leaves no hollow" in (thick.error or "")
    assert "not a face of the active part" in (off.error or "")
    assert "positive number" in (bad.error or "")


@pytest.mark.asyncio
async def test_mock_draft() -> None:
    adapter = await _block()

    widened = await adapter.add_draft(["mock:2", "mock:3"], "mock:5", 5)
    narrowed = await adapter.add_draft(["mock:2"], "Front Plane", 5, reverse=True)
    same = await adapter.add_draft(["mock:2"], "mock:2", 5)
    plane = await adapter.add_draft(["mock:2"], "Side Plane", 5)
    off = await adapter.add_draft([[50.0, 50.0, 50.0]], "Top Plane", 5)
    off_neutral = await adapter.add_draft(["mock:2"], [50.0, 50.0, 50.0], 5)
    bad = await adapter.add_draft(["mock:2"], "Top Plane", 0)

    assert widened.data["material"] == "added" and widened.data["faces_drafted"] == 2
    assert narrowed.data["material"] == "removed"
    assert narrowed.data["name"] == "Draft2"
    assert "cannot also be a face to draft" in (same.error or "")
    assert "No reference plane named 'Side Plane'" in (plane.error or "")
    assert "not a face of the active part" in (off.error or "")
    assert "not a face of the active part" in (off_neutral.error or "")
    assert "positive number" in (bad.error or "")


@pytest.mark.asyncio
async def test_mock_rib_and_documents() -> None:
    empty = MockSolidWorksAdapter({})
    await empty.connect()
    await empty.create_part()
    none = await empty.add_rib(3)
    adapter = await _block()

    rib = await adapter.add_rib(3, direction="Normal")
    missing = await adapter.add_rib(3, sketch="Sketch9")
    bad = await adapter.add_rib(3, direction="up")
    no_doc = MockSolidWorksAdapter({})
    await no_doc.connect()

    assert "There is no sketch for the rib" in (none.error or "")
    assert rib.data["name"] == "Rib1" and rib.data["direction"] == "normal"
    assert rib.data["change"]["volume_delta_mm3"] == 150.0
    assert "No sketch 'Sketch9' for the rib" in (missing.error or "")
    assert "'parallel' or 'normal'" in (bad.error or "")
    for call in (
        no_doc.add_shell([], 1),
        no_doc.add_draft(["mock:0"], "Top Plane", 5),
        no_doc.add_rib(3),
    ):
        assert not (await call).is_success
