"""Mock-adapter parity for exploded views per configuration."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _assembly() -> tuple[MockSolidWorksAdapter, str]:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    await adapter.insert_component("block.SLDPRT", 0, 0, 0)
    return adapter, (await adapter.list_components()).data[0]


@pytest.mark.asyncio
async def test_views_per_configuration() -> None:
    adapter, b = await _assembly()

    await adapter.add_explode_step([b], "x", 30)
    second = await adapter.add_exploded_view()
    await adapter.add_explode_step([b], "y", 20)
    first = await adapter.set_exploded(True, "exploded view1")
    await adapter.add_configuration("Spread")
    spread = await adapter.add_exploded_view()
    collapsed = await adapter.set_exploded(False)
    across = await adapter.set_exploded(True, "Exploded View2")

    assert second.data["added"] == "Exploded View2" and second.data["steps"] == []
    assert first.data["view"] == "Exploded View1"
    assert [s["distance_mm"] for s in first.data["steps"]] == [30.0]
    assert spread.data["configuration"] == "Spread"
    assert spread.data["views_by_configuration"] == {
        "Default": ["Exploded View1", "Exploded View2"],
        "Spread": ["Exploded View3"],
    }
    assert collapsed.data["exploded"] is False
    assert across.data["configuration"] == "Default"
    assert across.data["view"] == "Exploded View2"
    assert [s["distance_mm"] for s in across.data["steps"]] == [20.0]


@pytest.mark.asyncio
async def test_view_refusals() -> None:
    adapter, _ = await _assembly()
    part = MockSolidWorksAdapter({})
    await part.connect()
    await part.create_part()

    bad = await adapter.set_exploded(True, " ")
    unknown = await adapter.set_exploded(True, "Exploded View9")
    on_part = await part.add_exploded_view()

    assert "view must be an exploded view's name" in (bad.error or "")
    assert "No exploded view named 'Exploded View9'" in (unknown.error or "")
    assert "add_exploded_view needs an active assembly document" in (
        on_part.error or ""
    )


@pytest.mark.asyncio
async def test_switching_without_tracked_configurations() -> None:
    adapter, b = await _assembly()
    await adapter.add_explode_step([b], "x", 30)
    adapter._current_model.configuration = "Other"  # as if switched outside

    back = await adapter.set_exploded(True, "Exploded View1")

    assert back.data["configuration"] == "Default"
