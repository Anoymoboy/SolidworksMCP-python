"""Mock-adapter parity for design tables."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

DEPTH = "D1@Boss-Extrude1"
ROWS = [{"configuration": "A", "values": [10]}, {"configuration": "B", "values": [20]}]


async def _part() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    return adapter


@pytest.mark.asyncio
async def test_design_table() -> None:
    adapter = await _part()

    empty = await adapter.read_design_table()
    made = await adapter.create_design_table([DEPTH], ROWS)
    listed = await adapter.list_configurations()
    in_b = await adapter.get_dimension_in_configuration(DEPTH, "B")
    read = await adapter.read_design_table()
    edited = await adapter.edit_design_table(
        {"b": {DEPTH: 25}}, [{"configuration": "C", "values": [30]}]
    )
    deleted = await adapter.delete_design_table()
    after = await adapter.read_design_table()

    assert empty.data["exists"] is False
    assert made.data["values"] == {"A": {DEPTH: 10.0}, "B": {DEPTH: 20.0}}
    assert {"A", "B"} <= set(listed.data)
    assert in_b.data["value"] == 20.0
    assert read.data["rows"][1] == {"configuration": "B", "values": {DEPTH: "20"}}
    assert edited.data["values"] == {"B": {DEPTH: 25.0}, "C": {DEPTH: 30.0}}
    assert "C" in edited.data["configurations"]
    assert deleted.data["deleted"] is True and "C" in deleted.data["configurations"]
    assert after.data["exists"] is False


@pytest.mark.asyncio
async def test_design_table_refusals() -> None:
    adapter = await _part()
    drawing = MockSolidWorksAdapter({})
    await drawing.connect()
    await drawing.create_drawing()

    results = [
        await adapter.create_design_table([], ROWS),
        await adapter.create_design_table(["D9@Nothing"], ROWS),
        await adapter.edit_design_table(),
        await adapter.edit_design_table({"A": {DEPTH: 1}}),
        await adapter.delete_design_table(),
    ]
    await adapter.create_design_table([DEPTH], ROWS)
    results += [
        await adapter.create_design_table([DEPTH], ROWS),
        await adapter.edit_design_table({"Z": {DEPTH: 1}}),
        await adapter.edit_design_table({"A": {"D2@X": 1}}),
        await adapter.edit_design_table(
            add_rows=[{"configuration": "a", "values": [1]}]
        ),
        await adapter.edit_design_table(
            add_rows=[{"configuration": "N", "values": []}]
        ),
        await drawing.read_design_table(),
        await drawing.create_design_table([DEPTH], ROWS),
        await drawing.edit_design_table({"A": {DEPTH: 1}}),
        await drawing.delete_design_table(),
    ]

    assert "parameters must list" in (results[0].error or "")
    assert "Dimension 'D9@Nothing' not found" in (results[1].error or "")
    assert "Give cells to change or add_rows" in (results[2].error or "")
    assert "has no design table" in (results[3].error or "")
    assert "has no design table" in (results[4].error or "")
    assert "already has a design table" in (results[5].error or "")
    assert "No row 'Z'" in (results[6].error or "")
    assert "No parameter 'D2@X'" in (results[7].error or "")
    assert "already has a row 'a'" in (results[8].error or "")
    assert "needs 1 value(s)" in (results[9].error or "")
    assert all("needs an active part" in (r.error or "") for r in results[10:])
