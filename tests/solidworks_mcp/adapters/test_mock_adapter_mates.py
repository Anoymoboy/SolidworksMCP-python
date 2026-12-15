"""Mock-adapter parity for listing, editing and deleting mates."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _assembly() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    await adapter.insert_component("block.SLDPRT", 0, 0, 0)
    await adapter.insert_component("block.SLDPRT", 0.05, 0, 0)
    a, b = (await adapter.list_components()).data[:2]
    await adapter.add_mate(a, b, "Top Plane", "Top Plane", "coincident")
    await adapter.add_mate(a, b, "Front Plane", "Front Plane", "distance", distance=15)
    await adapter.add_mate(a, b, "Right Plane", "Right Plane", "angle", angle=30)
    return adapter


@pytest.mark.asyncio
async def test_list_edit_and_delete() -> None:
    adapter = await _assembly()

    listed = await adapter.list_mates()
    distance = await adapter.edit_mate("distance1", distance_mm=30, flip=True)
    angle = await adapter.edit_mate("Angle1", angle_deg=60)
    deleted = await adapter.delete_mate("Distance1")

    assert [m["name"] for m in listed.data["mates"]] == [
        "Coincident1",
        "Distance1",
        "Angle1",
    ]
    assert listed.data["mates"][1]["distance_mm"] == 15.0
    assert distance.data["mate"]["distance_mm"] == 30.0
    assert distance.data["mate"]["flipped"] is True
    assert distance.data["before"]["distance_mm"] == 15.0
    assert angle.data["mate"]["angle_deg"] == 60.0
    assert deleted.data["deleted"] == "Distance1" and deleted.data["count"] == 2


@pytest.mark.asyncio
async def test_a_value_per_configuration() -> None:
    adapter = await _assembly()
    await adapter.add_configuration("PoseB")

    this = await adapter.edit_mate("Distance1", distance_mm=30, configurations="this")
    named = await adapter.edit_mate("Angle1", angle_deg=45, configurations=["default"])
    every = await adapter.edit_mate("Distance1", distance_mm=20, configurations="all")
    unknown = await adapter.edit_mate("Distance1", distance_mm=5, configurations="X")
    flip = await adapter.edit_mate("Distance1", flip=True, configurations="this")

    assert this.data["scope"] == "this" and this.data["values"] == {"PoseB": 30.0}
    assert this.data["active"] == "PoseB"
    assert named.data["values"] == {"Default": 45.0}
    assert every.data["scope"] == "all" and "values" not in every.data
    assert "No configuration named 'X'" in (unknown.error or "")
    assert "flip turns the mate over" in (flip.error or "")


@pytest.mark.asyncio
async def test_mate_refusals() -> None:
    adapter = await _assembly()
    part = MockSolidWorksAdapter({})
    await part.connect()
    await part.create_part()

    results = [
        await adapter.edit_mate("Distance1"),
        await adapter.edit_mate("Nope", distance_mm=1),
        await adapter.edit_mate("Angle1", distance_mm=1),
        await adapter.edit_mate("Distance1", angle_deg=10),
        await adapter.delete_mate(""),
        await adapter.delete_mate("Nope"),
        await part.list_mates(),
        await part.delete_mate("Distance1"),
    ]

    assert "nothing to change" in (results[0].error or "")
    assert "No mate named 'Nope'" in (results[1].error or "")
    assert "is an angle mate" in (results[2].error or "")
    assert "is a distance mate" in (results[3].error or "")
    assert "name must be a mate's name" in (results[4].error or "")
    assert "No mate named 'Nope'" in (results[5].error or "")
    assert "needs an active assembly" in (results[6].error or "")
    assert "needs an active assembly" in (results[7].error or "")


@pytest.mark.asyncio
async def test_lock_and_limit_mates() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    await adapter.insert_component("block.SLDPRT", 0, 0, 0)
    await adapter.insert_component("block.SLDPRT", 0.05, 0, 0)

    lock = await adapter.add_mate("component-1", "component-2", mate_type="lock")
    limit = await adapter.add_mate(
        "component-1", "component-2", mate_type="distance", distance=30, limits=[10, 50]
    )
    bad = await adapter.add_mate("component-1", "component-2", limits=[10, 50])
    listed = await adapter.list_mates()

    assert lock.data["limits"] is None
    assert limit.data["limits"] == {"min": 10.0, "max": 50.0}
    assert "distance or angle mate only" in (bad.error or "")
    assert [m["name"] for m in listed.data["mates"]] == ["Lock1", "LimitDistance1"]
    assert listed.data["mates"][1]["limits"] == {"min": 10.0, "max": 50.0}
