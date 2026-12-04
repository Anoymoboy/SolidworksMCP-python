"""Mock-adapter parity for symmetry fixtures and torques (add-simulation-setup-controls)."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _block() -> MockSolidWorksAdapter:
    """The mock's 10 mm block with a 2 mm hole along Z (face ``mock:6``)."""
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    await adapter.create_sketch("Front")
    await adapter.add_rectangle(0, 0, 10, 10)
    await adapter.add_circle(5, 5, 2)
    await adapter.exit_sketch()
    await adapter.create_extrusion(ExtrusionParameters(depth=10))
    assert (await adapter.create_study("S")).is_success
    assert (await adapter.set_study_material("AISI 1020")).is_success
    return adapter


@pytest.mark.asyncio
async def test_symmetry_fixture_and_torque() -> None:
    adapter = await _block()

    sym = await adapter.add_fixture(["mock:1"], "symmetry")
    curved = await adapter.add_fixture(["mock:6"], "symmetry")
    force = await adapter.add_load(["mock:0"], "force", 10.0)
    torque = await adapter.add_load(["mock:6"], "torque", 25.0)
    named = await adapter.add_load(["mock:6"], "torque", 5.0, axis="Axis1")

    assert sym.data["name"] == "Symmetry-1" and sym.data["fixture_type"] == "symmetry"
    assert "symmetry fixture needs plane faces" in (curved.error or "")
    assert force.data["name"] == "Force-1"
    assert torque.data["name"] == "Torque-1" and torque.data["units"] == "N·m"
    assert torque.data["axis"] == {
        "name": "Axis1",
        "created": True,
        "axis_point_mm": [5.0, 5.0, 0.0],
        "axis_direction": [0.0, 0.0, 1.0],
        "sense": "right-hand about axis_direction",
    }
    assert named.data["name"] == "Torque-2"
    assert named.data["axis"]["created"] is False
    counts = (await adapter.list_studies()).data["studies"][0]
    assert (counts["fixture_count"], counts["load_count"]) == (1, 3)
    run = await adapter.run_study()
    assert run.is_success  # a torque adds no force: the force alone reacts


@pytest.mark.asyncio
async def test_torque_refusals() -> None:
    adapter = await _block()

    flat = await adapter.add_load(["mock:0"], "torque", 5.0)
    unknown = await adapter.add_load(["mock:6"], "torque", 5.0, axis="Axis9")
    aimed = await adapter.add_load(["mock:6"], "torque", 5.0, "Top Plane")
    stray = await adapter.add_load(["mock:0"], "pressure", 5.0, axis="Axis1")

    assert "torque needs cylindrical faces or axis" in (flat.error or "")
    assert "No reference axis named 'Axis9'" in (unknown.error or "")
    assert "takes no direction" in (aimed.error or "")
    assert "axis applies to a torque" in (stray.error or "")


@pytest.mark.asyncio
async def test_a_torque_on_an_assembly_needs_an_axis() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    await adapter.insert_component("bar.sldprt", 0, 0, 0)
    await adapter.create_study("S")

    refused = await adapter.add_load(
        [{"component": "component-1", "point_mm": [10.0, 5.0, 5.0]}], "torque", 5.0
    )

    assert "On an assembly a torque needs axis" in (refused.error or "")


@pytest.mark.asyncio
async def test_mock_list_and_remove() -> None:
    adapter = await _block()
    await adapter.add_fixture(["mock:1"])
    await adapter.add_load(["mock:0"], "force", 1000.0)
    await adapter.add_load(["mock:0"], "force", 1000.0)
    await adapter.add_remote_load(
        ["mock:0"], [1.0, 0.0, 0.0], [20.0, 5.0, 5.0], "rigid"
    )
    await adapter.add_gravity("Top Plane")
    await adapter.run_study()

    listed = (await adapter.list_study_setup()).data
    removed = await adapter.remove_study_item("force-2")
    again = await adapter.add_load(["mock:0"], "force", 5.0)

    assert [(i["name"], i["kind"], i["type"]) for i in listed["items"]] == [
        ("Fixed-1", "fixture", "fixed"),
        ("Force-1", "load", "force"),
        ("Force-2", "load", "force"),
        ("Remote Load-1", "load", "remote"),
        ("Gravity-1", "load", "gravity"),
    ]
    assert listed["counts"]["load"] == 4
    assert removed.data["removed"] == {
        "name": "Force-2",
        "kind": "load",
        "type": "force",
    }
    assert removed.data["results_stale"] is True
    assert again.data["name"] == "Force-3"  # names are not reused
    studies = (await adapter.list_studies()).data["studies"][0]
    assert studies["load_count"] == 4


@pytest.mark.asyncio
async def test_mock_remove_refusals() -> None:
    adapter = await _block()
    await adapter.add_fixture(["mock:1"])
    await adapter.add_load(["mock:0"], "force", 10.0)

    unknown = await adapter.remove_study_item("Force-9")
    blank = await adapter.remove_study_item("")
    other = await adapter.list_study_setup("Nope")
    other_remove = await adapter.remove_study_item("Fixed-1", "Nope")
    fixed = await adapter.remove_study_item("Fixed-1")

    assert "has no item named 'Force-9'" in (unknown.error or "")
    assert "Fixed-1, Force-1" in (unknown.error or "")
    assert "study item's name" in (blank.error or "")
    assert "Nope" in (other.error or "") and "Nope" in (other_remove.error or "")
    assert fixed.data["results_stale"] is False
    assert fixed.data["counts"]["fixture"] == 0


@pytest.mark.asyncio
async def test_mock_setup_on_an_assembly_and_without_a_document() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert "No active model" in ((await adapter.list_study_setup()).error or "")
    assert "No active model" in (
        (await adapter.remove_study_item("Fixed-1")).error or ""
    )
    await adapter.create_assembly()
    await adapter.insert_component("C:/parts/a.sldprt")
    await adapter.insert_component("C:/parts/b.sldprt", 50, 0, 0)
    await adapter.create_study("S")
    a = {"component": "component-1", "point_mm": [10.0, 5.0, 5.0]}
    b = {"component": "component-2", "point_mm": [0.0, 5.0, 5.0]}
    await adapter.add_contact_set([a], [b])
    await adapter.add_pin_connector([a], [b])
    adapter._mock_sim()["studies"][0]["mesh_controls"] = [
        {"name": "Control-1", "entities": 1}
    ]

    listed = (await adapter.list_study_setup()).data
    gone = await adapter.remove_study_item("Contact Set-1")

    assert [(i["kind"], i["type"]) for i in listed["items"]] == [
        ("contact_set", "no_penetration"),
        ("connector", "pin"),
        ("mesh_control", "mesh_control"),
    ]
    assert listed["items"][2]["suppressed"] is None
    assert gone.data["counts"]["contact_set"] == 0
