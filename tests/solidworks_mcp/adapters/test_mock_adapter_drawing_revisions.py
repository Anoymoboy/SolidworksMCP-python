"""Mock-adapter parity for revision tables."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _drawing() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_drawing()
    return adapter


@pytest.mark.asyncio
async def test_revisions() -> None:
    adapter = await _drawing()

    empty = await adapter.list_revisions()
    first = await adapter.add_revision("Initial release")
    second = await adapter.add_revision("Hole moved", date="2026-12-06", approved="MS")
    other_sheet = await adapter.add_sheet("Parts")
    on_parts = await adapter.list_revisions()

    assert empty.data["table"] is False and empty.data["count"] == 0
    assert first.data["added"]["revision"] == "A" and first.data["table_created"]
    assert second.data["added"]["revision"] == "B"
    assert second.data["added"]["date"] == "2026-12-06"
    assert second.data["current"] == "B" and second.data["table_created"] is False
    assert other_sheet.is_success and on_parts.data["table"] is False


@pytest.mark.asyncio
async def test_revision_refusals() -> None:
    adapter = await _drawing()
    await adapter.add_revision("Initial release", "A")
    part = MockSolidWorksAdapter({})
    await part.connect()
    await part.create_part()

    results = [
        await adapter.add_revision(""),
        await adapter.add_revision("Again", "a"),
        await adapter.add_revision("Bad date", date="tomorrow"),
        await part.list_revisions(),
        await part.add_revision("X"),
    ]

    assert "description must say what changed" in (results[0].error or "")
    assert "Revision 'a' is already in the table" in (results[1].error or "")
    assert "date must be YYYY-MM-DD" in (results[2].error or "")
    assert all("needs an active drawing" in (r.error or "") for r in results[3:])
