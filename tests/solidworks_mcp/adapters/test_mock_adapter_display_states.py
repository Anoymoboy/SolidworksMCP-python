"""Mock-adapter parity for display states."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

FIRST = "<Default>_Display State 1"


async def _doc(kind: str = "part") -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await getattr(adapter, f"create_{kind}")()
    return adapter


@pytest.mark.asyncio
async def test_add_rename_apply_and_list() -> None:
    adapter = await _doc()

    added = await adapter.add_display_state("Painted")
    renamed = await adapter.rename_display_state("painted", "Blue")
    applied = await adapter.apply_display_state(FIRST)
    listed = await adapter.list_display_states()

    assert added.data == {
        "name": "Painted",
        "configuration": "Default",
        "display_states": ["Painted", FIRST],
        "active": "Painted",
    }
    assert renamed.data["previous_name"] == "Painted"
    assert applied.data["previous"] == "Blue" and applied.data["active"] == FIRST
    assert listed.data["display_states"] == [FIRST, "Blue"]


@pytest.mark.asyncio
async def test_per_configuration_and_in_an_assembly() -> None:
    adapter = await _doc()
    await adapter.add_configuration("Long")
    assembly = await _doc("assembly")

    long = await adapter.list_display_states()
    in_assembly = await assembly.add_display_state("Exploded look")

    assert long.data["configuration"] == "Long"
    assert long.data["display_states"] == ["<Long>_Display State 1"]
    assert in_assembly.data["active"] == "Exploded look"


@pytest.mark.asyncio
async def test_refusals() -> None:
    adapter = await _doc()
    await adapter.add_display_state("Blue")
    drawing = await _doc("drawing")

    results = {
        "blank": await adapter.add_display_state(" "),
        "exists": await adapter.add_display_state("BLUE"),
        "blank new": await adapter.rename_display_state("Blue", ""),
        "unknown": await adapter.rename_display_state("Red", "Green"),
        "taken": await adapter.rename_display_state("Blue", FIRST),
        "blank apply": await adapter.apply_display_state(""),
        "not there": await adapter.apply_display_state("Red"),
        "drawing": await drawing.list_display_states(),
        "drawing add": await drawing.add_display_state("Blue"),
        "drawing rename": await drawing.rename_display_state("Blue", "Red"),
        "drawing apply": await drawing.apply_display_state("Blue"),
    }

    errors = {k: r.error or "" for k, r in results.items()}
    assert "name must be a display state name" in errors["blank"]
    assert "Display state 'BLUE' already exists" in errors["exists"]
    assert "new_name must be a display state name" in errors["blank new"]
    assert "No display state named 'Red'" in errors["unknown"]
    assert f"Display state '{FIRST}' already exists" in errors["taken"]
    assert "name must be a display state name" in errors["blank apply"]
    assert "No display state named 'Red'" in errors["not there"]
    assert all(
        "needs an active assembly or part document" in errors[k]
        for k in errors
        if k.startswith("drawing")
    )
