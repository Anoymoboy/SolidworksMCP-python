"""Mock-adapter parity for the static simulation methods (add-static-simulation)."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _block(hole: bool = False) -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    await adapter.create_sketch("Front")
    await adapter.add_rectangle(0, 0, 10, 10)
    if hole:
        await adapter.add_circle(5, 5, 2)
    await adapter.exit_sketch()
    await adapter.create_extrusion(ExtrusionParameters(depth=10))
    return adapter


@pytest.mark.asyncio
async def test_full_workflow() -> None:
    adapter = await _block(hole=True)

    created = await adapter.create_study("Static 1")
    assert created.is_success
    assert created.data == {
        "name": "Static 1",
        "study_type": "static",
        "material": None,
    }

    material = await adapter.set_study_material("AISI 1020")
    assert material.data["material"] == "AISI 1020"
    assert material.data["elastic_modulus_mpa"] == 200000.0
    assert material.data["study"] == "Static 1"

    fixture = await adapter.add_fixture(["mock:1"])
    assert fixture.data["fixture_type"] == "fixed"
    assert fixture.data["name"] == "Fixed-1"
    assert fixture.data["faces"] == [
        {"face_id": "mock:1", "surface": "plane", "area_mm2": 100.0}
    ]

    load = await adapter.add_load([[10.0, 5.0, 5.0]], "force", 1000.0)
    assert load.data["units"] == "N" and load.data["direction"] == "normal"
    assert load.data["faces"][0]["face_id"] == "mock:0"

    listed = (await adapter.list_studies()).data
    entry = listed["studies"][0]
    assert listed["active_study"] == "Static 1" and listed["simulation_loaded"]
    assert entry["material"] == "AISI 1020"
    assert (entry["fixture_count"], entry["load_count"]) == (1, 1)
    assert not entry["meshed"] and not entry["has_results"]

    run = await adapter.run_study()
    assert run.data["meshed_with_defaults"] is True

    results = (await adapter.get_study_results()).data
    stretch = results["displacement_mm"]["max_resultant"]["value"]
    assert stretch == pytest.approx(1000 * 10 / (200000 * 100))
    assert results["von_mises_mpa"]["max"]["value"] == pytest.approx(10.0)
    assert results["factor_of_safety"]["min"] == pytest.approx(35.1571, rel=1e-4)

    after = (await adapter.list_studies()).data["studies"][0]
    assert after["meshed"] and after["has_results"] and after["node_count"] > 0


@pytest.mark.asyncio
async def test_pressure_plane_force_mesh_and_hole_point() -> None:
    adapter = await _block(hole=True)
    await adapter.create_study("S")

    pressure = await adapter.add_load(["mock:0"], "pressure", 2.0, reverse=True)
    assert pressure.data["units"] == "MPa" and pressure.data["reverse"] is True

    plane = await adapter.add_load([[7.0, 5.0, 5.0]], "force", 5.0, "Top Plane")
    assert plane.data["direction"] == "Top Plane"
    assert plane.data["faces"][0]["surface"] == "cylinder"

    meshed = await adapter.mesh_study("draft", 2.0)
    assert meshed.data["quality"] == "draft" and meshed.data["element_size_mm"] == 2.0

    await adapter.set_study_material("ABS")
    off_centre = await adapter.add_fixture([[0.0, 2.0, 3.0]])  # any point on -X
    assert off_centre.data["faces"][0]["face_id"] == "mock:1"
    run = await adapter.run_study("S")
    assert run.data["meshed_with_defaults"] is False
    results = (await adapter.get_study_results("S")).data
    assert results["factor_of_safety"]["min"] is None  # ABS has no yield in the mock


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("call", "fragment"),
    [
        (("create_study", (" ",)), "study name is required"),
        (("create_study", ("S", "frequency")), "study_type"),
        (("add_fixture", (["mock:0"], "roller")), "fixture_type"),
        (("add_load", (["mock:0"], "force", 0)), "positive number"),
        (("add_load", (["mock:0"], "pressure", 1, "Top Plane")), "normal to its faces"),
        (("mesh_study", ("fine",)), "quality"),
        (("mesh_study", ("high", -1)), "element_size_mm"),
    ],
)
async def test_invalid_input(call: tuple, fragment: str) -> None:
    adapter = await _block()
    method, args = call

    result = await getattr(adapter, method)(*args)

    assert not result.is_success and fragment in (result.error or "")


@pytest.mark.asyncio
async def test_study_errors() -> None:
    adapter = await _block()
    no_study = await adapter.add_fixture(["mock:0"])
    assert "call create_study first" in (no_study.error or "")
    assert (await adapter.list_studies()).data == {
        "studies": [],
        "active_study": None,
        "simulation_loaded": True,
    }

    await adapter.create_study("S")
    assert "already exists" in ((await adapter.create_study("S")).error or "")
    unknown = await adapter.run_study("Nope")
    assert "studies: S" in (unknown.error or "")
    not_run = await adapter.get_study_results()
    assert "call run_study first" in (not_run.error or "")
    incomplete = await adapter.run_study()
    assert "a material" in (incomplete.error or "")
    assert "a fixture" in (incomplete.error or "") and "a load" in (
        incomplete.error or ""
    )

    bad_material = await adapter.set_study_material("Unobtainium")
    assert "list_available_materials" in (bad_material.error or "")
    for faces in (["mock:99"], ["pr1:abc"], [[500.0, 500.0, 500.0]], []):
        bad = await adapter.add_fixture(faces)
        assert not bad.is_success
    plane = await adapter.add_load(["mock:0"], "force", 1.0, "Side Plane")
    assert "No reference plane" in (plane.error or "")
    bad_face = await adapter.add_load(["mock:42"], "force", 1.0)
    assert "not a face of the active part" in (bad_face.error or "")
    wrong_study = await adapter.add_load(["mock:0"], "force", 1.0, study="X")
    assert "No study named" in (wrong_study.error or "")
    assert (await adapter.list_studies()).data["studies"][0]["fixture_count"] == 0

    for method in ("set_study_material", "mesh_study", "get_study_results"):
        result = await getattr(adapter, method)(
            *(("AISI 1020", None, "X") if method == "set_study_material" else ()),
            **({} if method == "set_study_material" else {"study": "X"}),
        )
        assert "No study named" in (result.error or "")


@pytest.mark.asyncio
async def test_needs_a_part() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert (await adapter.create_study("S")).error == "No active model"
    await adapter.create_assembly()
    for method, args in (
        ("create_study", ("S",)),
        ("list_studies", ()),
        ("run_study", ()),
        ("add_load", (["mock:0"], "force", 1.0)),
        ("add_fixture", (["mock:0"],)),
        ("set_study_material", ("AISI 1020",)),
        ("mesh_study", ()),
        ("get_study_results", ()),
    ):
        result = await getattr(adapter, method)(*args)
        assert "requires an active part" in (result.error or ""), method
