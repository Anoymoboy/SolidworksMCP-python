"""Mock-adapter parity for drawing annotation edits and exploded views."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _drawing() -> tuple[MockSolidWorksAdapter, str]:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_drawing()
    placed = await adapter.create_drawing_view(
        {"model_path": "plate.SLDPRT", "orientation": "front"}
    )
    view = placed.data["name"]
    await adapter.add_note({"text": "FIRST", "position_x": 10, "position_y": 10})
    await adapter.add_note({"text": "SECOND", "position_x": 10, "position_y": 20})
    made = await adapter.add_dimension(view, "horizontal", [[0, 20, 10], [60, 20, 10]])
    assert made.is_success, made.error
    return adapter, view


@pytest.mark.asyncio
async def test_edit_and_delete() -> None:
    adapter, view = await _drawing()

    note = await adapter.edit_drawing_annotation(
        "DetailItem1", text="EDITED", position_mm=[30, 40]
    )
    dim = await adapter.edit_drawing_annotation(
        "RD1", view, dimension_text={"suffix": " TYP"}
    )
    gone = await adapter.delete_drawing_annotation("DetailItem1")
    # The second note keeps its name after the first goes.
    second = await adapter.edit_drawing_annotation("DetailItem2", text="STILL")
    dim_gone = await adapter.delete_drawing_annotation("RD1", view)
    listed = await adapter.analyze_drawing_annotations()

    assert note.data == {
        "view": "Sheet1",
        "name": "DetailItem1",
        "type": "note",
        "position_mm": [30.0, 40.0],
        "old_position_mm": [10.0, 10.0],
        "new_position_mm": [30.0, 40.0],
        "text": "EDITED",
    }
    assert dim.data["dimension_text"]["suffix"] == " TYP"
    assert dim.data["position_mm"] == [100, 180]
    assert gone.data["deleted"] == {
        "view": "Sheet1",
        "name": "DetailItem1",
        "type": "note",
    }
    assert second.data["text"] == "STILL"
    assert dim_gone.data["count"] == 1
    assert [a["name"] for a in listed.data["annotations"]] == ["DetailItem2"]


@pytest.mark.asyncio
async def test_refusals_and_exploded_views() -> None:
    adapter, view = await _drawing()
    bad = await adapter.edit_drawing_annotation("RD1")
    text_on_dim = await adapter.edit_drawing_annotation("RD1", text="60")
    parts_on_note = await adapter.edit_drawing_annotation(
        "DetailItem1", dimension_text={"prefix": "2X "}
    )
    ghost = await adapter.delete_drawing_annotation("Ghost")
    blank = await adapter.delete_drawing_annotation(" ")
    out = await adapter.set_drawing_view_exploded(view.upper(), True)
    back = await adapter.set_drawing_view_exploded(view, False)
    unknown = await adapter.set_drawing_view_exploded("Nope", True)
    not_bool = await adapter.set_drawing_view_exploded(view, 1)  # type: ignore[arg-type]
    part = MockSolidWorksAdapter({})
    await part.connect()
    await part.create_part()
    on_part = [
        await part.edit_drawing_annotation("RD1", text="X"),
        await part.delete_drawing_annotation("RD1"),
        await part.set_drawing_view_exploded("V", True),
    ]

    assert "Nothing to change" in (bad.error or "")
    assert "text edits a note" in (text_on_dim.error or "")
    assert "dimension's" in (parts_on_note.error or "")
    assert "No annotation named 'Ghost'" in (ghost.error or "")
    assert "name must name it" in (blank.error or "")
    assert out.data == {
        "view": view,
        "exploded": True,
        "scale": None,
        "outline_mm": None,
        "outline_before_mm": None,
    }
    assert back.data["exploded"] is False
    assert "No view named 'Nope'" in (unknown.error or "")
    assert "exploded must be true" in (not_bool.error or "")
    assert all("drawing" in (r.error or "").lower() for r in on_part)
