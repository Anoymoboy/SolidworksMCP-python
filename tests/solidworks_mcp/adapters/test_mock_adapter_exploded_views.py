"""Mock-adapter parity for exploded views."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _assembly() -> tuple[MockSolidWorksAdapter, list[str]]:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    await adapter.insert_component("block.SLDPRT", 0, 0, 0)
    await adapter.insert_component("block.SLDPRT", 0.05, 0, 0)
    return adapter, (await adapter.list_components()).data[:2]


@pytest.mark.asyncio
async def test_explode() -> None:
    adapter, (a, b) = await _assembly()

    empty = await adapter.list_explode_steps()
    added = await adapter.add_explode_step([b.upper()], "-y", 25)
    collapsed = await adapter.set_exploded(False)
    deleted = await adapter.delete_explode_step("explode step1")

    assert empty.data == {
        "steps": [],
        "exploded": False,
        "configuration": "Default",
        "view": None,
        "views": [],
        "views_by_configuration": {"Default": []},
    }
    assert added.data["moved_mm"] == {b: [0.0, -25.0, 0.0]}
    assert added.data["steps"][0]["components"] == [b] and added.data["exploded"]
    assert collapsed.data["exploded"] is False and collapsed.data["view"]
    assert deleted.data["deleted"] == "Explode Step1" and deleted.data["steps"] == []
    assert a != b


@pytest.mark.asyncio
async def test_explode_refusals() -> None:
    adapter, _ = await _assembly()
    part = MockSolidWorksAdapter({})
    await part.connect()
    await part.create_part()

    results = [
        await adapter.add_explode_step([], "x", 1),
        await adapter.add_explode_step(["nope-1"], "x", 1),
        await adapter.set_exploded(True),
        await adapter.set_exploded(1),  # type: ignore[arg-type]
        await adapter.delete_explode_step(""),
        await adapter.delete_explode_step("Explode Step9"),
        await part.add_explode_step(["a-1"], "x", 1),
        await part.list_explode_steps(),
        await part.delete_explode_step("Explode Step1"),
        await part.set_exploded(True),
    ]

    assert "components must list" in (results[0].error or "")
    assert "No component named 'nope-1'" in (results[1].error or "")
    assert "has no exploded view yet" in (results[2].error or "")
    assert "exploded must be true" in (results[3].error or "")
    assert "name must be an explode step's name" in (results[4].error or "")
    assert "No explode step named 'Explode Step9'" in (results[5].error or "")
    assert all("needs an active assembly" in (r.error or "") for r in results[6:])


@pytest.mark.asyncio
async def test_auto_explode() -> None:
    adapter, (a, b) = await _assembly()
    lone = MockSolidWorksAdapter({})
    await lone.connect()
    await lone.create_assembly()

    done = await adapter.auto_explode()
    again = await adapter.auto_explode()
    nothing = await lone.auto_explode()

    assert done.data["moved"] == [b] and done.data["moved_mm"][a] == [0.0, 0.0, 0.0]
    assert done.data["steps"][0]["name"] == "Chain1" and done.data["exploded"]
    assert "already has explode steps" in (again.error or "")
    assert "did not explode the assembly" in (nothing.error or "")
