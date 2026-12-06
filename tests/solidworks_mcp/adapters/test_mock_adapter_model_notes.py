"""Mock-adapter parity for notes on the 3D model."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_notes() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_drawing()
    on_drawing = await adapter.add_model_note("A", [0, 0, 0])
    listed_drawing = await adapter.list_model_annotations()
    deleted_drawing = await adapter.delete_model_annotation("D")
    await adapter.create_part()

    pointed = await adapter.add_model_note("MACHINE", [80, 50, 10], [30, 20, 10])
    free = await adapter.add_model_note("PN", [0, 0, 0])
    listed = await adapter.list_model_annotations()
    gone = await adapter.delete_model_annotation("detailitem1")
    unknown = await adapter.delete_model_annotation("Nope")
    bad = await adapter.add_model_note("", [0, 0, 0])
    noname = await adapter.delete_model_annotation("")

    assert on_drawing.error and listed_drawing.error and deleted_drawing.error
    assert pointed.data["attached_to"] == ["face"] and free.data["leaders"] == 0
    assert listed.data["count"] == 2
    assert gone.data["deleted"]["text"] == "MACHINE" and gone.data["count"] == 1
    assert "No annotation named 'Nope'" in (unknown.error or "")
    assert "text must be" in (bad.error or "") and "name must be" in (
        noname.error or ""
    )
