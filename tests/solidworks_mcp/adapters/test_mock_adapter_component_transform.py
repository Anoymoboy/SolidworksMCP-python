"""The mock adapter places its canned 40 x 30 x 20 mm blocks as asked."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.fixture
async def adapter() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    return adapter


@pytest.mark.asyncio
async def test_insert_reports_the_placement(adapter) -> None:
    plain = await adapter.insert_component("block.sldprt", 100.0)
    turned = await adapter.insert_component(
        "block.sldprt", 100.0, 0.0, 0.0, [0, 0, 90], "Origin"
    )
    bad = await adapter.insert_component("block.sldprt", rotation=[1, 2])

    assert plain.data["transform"]["origin_mm"] == [80.0, -15.0, -10.0]
    assert plain.data["transform"]["fixed"] is True
    assert turned.data["anchor"] == "origin"
    assert turned.data["transform"]["origin_mm"] == [100.0, 0.0, 0.0]
    assert turned.data["transform"]["rotation_deg"] == [0.0, 0.0, 90.0]
    assert turned.data["transform"]["fixed"] is False
    assert "rotation must be" in (bad.error or "")


@pytest.mark.asyncio
async def test_read_and_set(adapter) -> None:
    await adapter.insert_component("block.sldprt")
    await adapter.insert_component("block.sldprt")
    adapter._component_placements.pop("component-2")

    read = await adapter.get_component_transform("COMPONENT-2")
    moved = await adapter.set_component_transform("component-2", [1.0, 2.0, 3.0])
    turned = await adapter.set_component_transform(
        "component-1", None, [90, 0, 0], "origin"
    )

    assert read.data["origin_mm"] == [-20.0, -15.0, -10.0]
    assert read.data["fixed"] is False
    assert moved.data["center_mm"] == [1.0, 2.0, 3.0]
    assert moved.data["before"]["center_mm"] == [0.0, 0.0, 0.0]
    assert moved.data["moved_as_asked"] is True
    assert turned.data["origin_mm"] == [-20.0, -15.0, -10.0]
    assert turned.data["rotation_deg"] == [90.0, 0.0, 0.0]
    assert turned.data["fixed"] is True


@pytest.mark.asyncio
async def test_refusals(adapter) -> None:
    await adapter.insert_component("block.sldprt")
    errors = [
        (await adapter.get_component_transform(" ")).error,
        (await adapter.get_component_transform("nope-1")).error,
        (await adapter.set_component_transform("component-1", [1, 2])).error,
        (await adapter.set_component_transform(" ", [1, 2, 3])).error,
        (await adapter.set_component_transform("component-1")).error,
        (await adapter.set_component_transform("nope-1", [1, 2, 3])).error,
    ]
    await adapter.create_part()
    errors.append((await adapter.get_component_transform("component-1")).error)
    errors.append((await adapter.set_component_transform("c", [1, 2, 3])).error)

    assert errors[0] == errors[3] == "component is required."
    assert "No component named 'nope-1'" in errors[1]
    assert "position must be" in errors[2]
    assert errors[4] == "Give position_mm, rotation_deg or both."
    assert "No component named 'nope-1'" in errors[5]
    assert all(e for e in errors[6:])
