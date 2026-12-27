"""Mock-adapter parity for configurations and dimensions per configuration."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

DEPTH = "D1@Boss-Extrude1"


async def _part() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    return adapter


@pytest.mark.asyncio
async def test_add_activate_and_delete() -> None:
    adapter = await _part()

    long = await adapter.add_configuration("Long", description="the long one")
    quiet = await adapter.add_configuration(
        "Quiet", copy_from="default", activate=False
    )
    listed = await adapter.list_configurations()
    back = await adapter.activate_configuration("default")
    gone = await adapter.delete_configuration("quiet")

    assert long.data == {
        "name": "Long",
        "copied_from": "Default",
        "description": "the long one",
        "parent": None,
        "comment": "",
        "configurations": ["Default", "Long"],
        "active": "Long",
    }
    assert quiet.data["active"] == "Long" and quiet.data["copied_from"] == "Default"
    child = await adapter.add_configuration(
        "Child", derived=True, comment="note", activate=False
    )
    assert child.data["parent"] == "Default" and child.data["comment"] == "note"
    assert listed.data == ["Default", "Long", "Quiet"]
    assert back.data["name"] == "Default" and back.data["previous"] == "Long"
    assert adapter._current_model.configuration == "Default"
    assert gone.data == {
        "name": "Quiet",
        "configurations": ["Default", "Long"],
        "active": "Default",
    }


@pytest.mark.asyncio
async def test_refusals_change_nothing() -> None:
    adapter = await _part()
    only = await adapter.delete_configuration("Default")
    await adapter.add_configuration("Long")

    cases = {
        "exists": await adapter.add_configuration("long"),
        "no source": await adapter.add_configuration("X", copy_from="Nope"),
        "blank": await adapter.add_configuration(" "),
        "blank source": await adapter.add_configuration("X", copy_from=""),
        "activate unknown": await adapter.activate_configuration("Nope"),
        "activate blank": await adapter.activate_configuration(""),
        "delete active": await adapter.delete_configuration("Long"),
        "delete unknown": await adapter.delete_configuration("Nope"),
        "delete blank": await adapter.delete_configuration(""),
    }

    assert "only configuration" in (only.error or "")
    assert "'long' already exists; the model has: Default, Long" in (
        cases["exists"].error or ""
    )
    assert "No configuration named 'Nope'; the model has: Default, Long" in (
        cases["no source"].error or ""
    )
    assert "must be a configuration name" in (cases["blank"].error or "")
    assert "copy_from must be" in (cases["blank source"].error or "")
    assert "No configuration named" in (cases["activate unknown"].error or "")
    assert "must be a configuration name" in (cases["activate blank"].error or "")
    assert "activate another first" in (cases["delete active"].error or "")
    assert "No configuration named" in (cases["delete unknown"].error or "")
    assert "must be a configuration name" in (cases["delete blank"].error or "")
    assert (await adapter.list_configurations()).data == ["Default", "Long"]


@pytest.mark.asyncio
async def test_a_value_kept_to_one_configuration() -> None:
    adapter = await _part()
    await adapter.add_configuration("Long")

    set_long = await adapter.set_dimension_in_configurations(DEPTH, 20.0, ["long"])
    await adapter.activate_configuration("Default")
    in_default = await adapter.get_dimension(DEPTH)
    in_long = await adapter.get_dimension_in_configuration(DEPTH, "Long")

    assert set_long.data == {
        "name": DEPTH,
        "value": 20.0,
        "units": "mm",
        "scope": "named",
        "old_value": 50.0,
        "values": {"Long": 20.0},
        "active": "Long",
    }
    assert in_default.data == 50.0
    assert in_long.data["value"] == 20.0 and in_long.data["active"] == "Default"


@pytest.mark.asyncio
async def test_this_and_all_and_plain_set_dimension() -> None:
    adapter = await _part()
    await adapter.add_configuration("Long")

    this = await adapter.set_dimension_in_configurations(DEPTH, 30.0)
    plain = await adapter.set_dimension(DEPTH, 35.0)  # the active one only
    read = await adapter.get_dimension(DEPTH)
    default = await adapter.get_dimension_in_configuration(DEPTH, "Default")
    everywhere = await adapter.set_dimension_in_configurations(DEPTH, 15.0, "all")

    assert this.data["values"] == {"Long": 30.0} and this.data["scope"] == "this"
    assert plain.is_success and read.data == 35.0
    assert default.data["value"] == 50.0
    assert everywhere.data["values"] == {"Default": 15.0, "Long": 15.0}


@pytest.mark.asyncio
async def test_dimension_refusals() -> None:
    adapter = await _part()

    cases = {
        "scope": await adapter.set_dimension_in_configurations(DEPTH, 1.0, 5),
        "unknown config": await adapter.set_dimension_in_configurations(
            DEPTH, 1.0, ["Nope"]
        ),
        "unknown dimension": await adapter.set_dimension_in_configurations("D9@X", 1.0),
        "get blank": await adapter.get_dimension_in_configuration(DEPTH, ""),
        "get unknown config": await adapter.get_dimension_in_configuration(
            DEPTH, "Nope"
        ),
        "get unknown dimension": await adapter.get_dimension_in_configuration(
            "D9@X", "Default"
        ),
    }

    assert "configurations must be 'this', 'all'" in (cases["scope"].error or "")
    assert "No configuration named 'Nope'" in (cases["unknown config"].error or "")
    assert "'D9@X' not found" in (cases["unknown dimension"].error or "")
    assert "configuration must be" in (cases["get blank"].error or "")
    assert "No configuration named" in (cases["get unknown config"].error or "")
    assert "'D9@X' not found" in (cases["get unknown dimension"].error or "")


@pytest.mark.asyncio
async def test_configurations_need_a_part() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()

    added = await adapter.add_configuration("Long")
    back = await adapter.activate_configuration("Default")
    deleted = await adapter.delete_configuration("Long")
    results = [
        await adapter.get_dimension_in_configuration(DEPTH, "Long"),
        await adapter.set_dimension_in_configurations(DEPTH, 1.0),
    ]
    adapter._current_model.type = "Drawing"
    drawing = [
        await adapter.add_configuration("Long"),
        await adapter.activate_configuration("Default"),
        await adapter.delete_configuration("Default"),
    ]

    assert added.data["configurations"] == ["Default", "Long"]  # assemblies too
    assert back.data["active"] == "Default"
    assert deleted.data["configurations"] == ["Default"]
    assert all("needs an active part document" in (r.error or "") for r in results)
    assert all(
        "needs an active assembly or part document" in (r.error or "") for r in drawing
    )


@pytest.mark.asyncio
async def test_without_a_model_dimensions_use_the_shared_table() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()

    assert (await adapter.set_dimension(DEPTH, 12.0)).is_success
    assert (await adapter.get_dimension(DEPTH)).data == 12.0
