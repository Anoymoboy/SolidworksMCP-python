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
        "adaptive": {"method": "none"},
        "body_treatment": "solid",
        "shell_count": 0,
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
        (("create_study", ("S", "nonlinear")), "study_type"),
        (("create_study", ("S", "static", "none", 3)), "modes applies to"),
        (("create_study", ("S", "frequency", "none", 0)), "modes must be"),
        (("create_study", ("S", "buckling", "h")), "adaptive applies to static"),
        (("add_fixture", (["mock:0"], "cyclic")), "fixture_type"),
        (("create_study", ("S", "static", "p")), "adaptive"),
        (("mesh_study", ("high", None, None, "tet")), "mesher"),
        (("add_remote_load", (["mock:0"], [0, 0, 0], [0, 0, 0], "rigid")), "zero"),
        (("add_remote_load", (["mock:0"], [1, 0, 0], [0, 0], "rigid")), "location_mm"),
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
    await adapter.create_drawing()
    for method, args in (
        ("create_study", ("S",)),
        ("list_studies", ()),
        ("run_study", ()),
        ("add_load", (["mock:0"], "force", 1.0)),
        ("add_fixture", (["mock:0"],)),
        ("set_study_material", ("AISI 1020",)),
        ("mesh_study", ()),
        ("get_study_results", ()),
        ("add_remote_load", (["mock:0"], [1, 0, 0], [0, 0, 0], "rigid")),
        ("add_gravity", ()),
    ):
        result = await getattr(adapter, method)(*args)
        assert "requires an active part or assembly" in (result.error or ""), method
    await adapter.create_assembly()  # beams and the solid copy stay part-only
    for method in ("create_solid_copy", "set_study_beams"):
        result = await getattr(adapter, method)()
        assert "requires an active part document" in (result.error or ""), method


@pytest.mark.asyncio
async def test_c049_style_study() -> None:
    """Hinge on a hole, fixed face, distributed remote load, H-adaptive."""
    adapter = await _block(hole=True)
    created = await adapter.create_study("Q5", adaptive="h")
    assert created.data["adaptive"] == {
        "method": "h",
        "target_accuracy": 2,
        "accuracy_bias": 0.5,
        "max_loops": 3,
    }
    await adapter.set_study_material("AISI 1020")

    hinge = await adapter.add_fixture(["mock:6"], "hinge")  # the hole
    assert hinge.data["name"] == "Fixed-Hinge-1"
    flat = await adapter.add_fixture(["mock:6"], "roller")
    assert "roller fixture needs plane faces" in (flat.error or "")
    roller = await adapter.add_fixture(["mock:2"], "roller")
    # numbered per label, as SOLIDWORKS does
    assert roller.data["name"] == "Roller-Slider-1"
    fixed = await adapter.add_fixture(["mock:1"])
    assert fixed.data["name"] == "Fixed-1"
    remote = await adapter.add_remote_load(
        ["mock:3"], [10, 10, 10], [50, -50, 50], "distributed"
    )
    assert remote.data["name"] == "Remote Load-1"
    assert remote.data["connection"] == "distributed"
    assert remote.data["faces"][0]["face_id"] == "mock:3"

    refused = await adapter.mesh_study(mesher="curvature")
    assert "needs the standard mesher" in (refused.error or "")
    run = await adapter.run_study()
    assert run.data["adaptive"] == "h" and run.data["meshed_with_defaults"]

    results = (await adapter.get_study_results()).data
    assert results["reaction_force_n"] == {"x": -10.0, "y": -10.0, "z": -10.0}
    assert results["mesh"]["adaptive"] == "h"
    skipped = (await adapter.get_study_results(reactions=False)).data
    assert skipped["reaction_force_n"] is None
    assert results["mesh"]["node_count"] == 8 * 10000  # refined from the first mesh
    listed = (await adapter.list_studies()).data["studies"][0]
    assert listed["adaptive"] == "h" and listed["body_treatment"] == "solid"
    assert (listed["fixture_count"], listed["load_count"]) == (3, 1)

    mixed = await adapter.add_load(["mock:0"], "force", 1.0)
    assert mixed.is_success
    await adapter.run_study()
    assert (await adapter.get_study_results()).data["reaction_force_n"] is None
    assert (await adapter.mesh_study()).data["mesher"] == "standard"


@pytest.mark.asyncio
async def test_mesher_kept_between_meshes() -> None:
    adapter = await _block()
    await adapter.create_study("S")
    assert (await adapter.mesh_study()).data["mesher"] == "blended_curvature"
    assert (await adapter.mesh_study(mesher="curvature")).data["mesher"] == "curvature"
    assert (await adapter.mesh_study()).data["mesher"] == "curvature"


@pytest.mark.asyncio
async def test_create_solid_copy(tmp_path) -> None:  # noqa: ANN001
    adapter = await _block()
    unsaved = await adapter.create_solid_copy()
    # The mock part's path ("Mock:\\Part1") has no real folder to write to.
    assert "does not exist" in (unsaved.error or "")
    await adapter.set_material("AISI 1020")

    copy = await adapter.create_solid_copy(str(tmp_path / "copy.sldprt"))

    assert copy.data == {
        "path": str(tmp_path / "copy.sldprt"),
        "parasolid_path": str(tmp_path / "copy.x_t"),
        "material": "AISI 1020",
        "volume_mm3": {"original": 1000.0, "copy": 1000.0},
    }


@pytest.mark.asyncio
async def test_frequency_and_buckling_studies() -> None:
    adapter = await _block()

    freq = await adapter.create_study("F", "frequency", modes=4)
    assert (freq.data["study_type"], freq.data["modes"]) == ("frequency", 4)
    await adapter.set_study_material("AISI 1020")
    await adapter.add_fixture(["mock:1"])
    assert (await adapter.run_study()).is_success  # a frequency study needs no load
    load = await adapter.add_load([[10.0, 5.0, 5.0]], "force", 1000.0)
    assert "pre-stresses" in load.data["note"]
    remote = await adapter.add_remote_load(
        ["mock:0"], [0.0, 0.0, 5.0], [0.0, 0.0, 0.0], "rigid"
    )
    assert "pre-stresses" in remote.data["note"]
    gravity = await adapter.add_gravity()
    assert "pre-stresses" in gravity.data["note"]

    buck = await adapter.create_study("B", "buckling")
    assert buck.data["modes"] == 1
    await adapter.add_fixture(["mock:1"])
    refused = await adapter.run_study()
    assert "a load (add_load)" in (refused.error or "")
    plain = await adapter.add_load([[10.0, 5.0, 5.0]], "force", 1000.0)
    assert "note" not in plain.data

    listed = {s["name"]: s for s in (await adapter.list_studies()).data["studies"]}
    assert (listed["F"]["study_type"], listed["F"]["modes"]) == ("frequency", 4)
    assert (listed["B"]["study_type"], listed["B"]["modes"]) == ("buckling", 1)


@pytest.mark.asyncio
async def test_remote_load_needs_a_study_and_a_face() -> None:
    adapter = await _block()
    await adapter.create_study("S")
    args = ([0.0, 0.0, 5.0], [0.0, 0.0, 0.0], "rigid")

    unknown = await adapter.add_remote_load(["mock:0"], *args, study="Nope")
    assert "No study named 'Nope'" in (unknown.error or "")
    off = await adapter.add_remote_load([[500.0, 500.0, 500.0]], *args)
    assert "is not a face of the active part" in (off.error or "")


@pytest.mark.asyncio
async def test_mock_frequency_and_buckling_results() -> None:
    adapter = await _block()
    await adapter.create_study("F", "frequency", modes=3)
    await adapter.set_study_material("AISI 1020")
    await adapter.add_fixture(["mock:1"])
    await adapter.run_study()

    freq = (await adapter.get_study_results()).data
    assert freq["study_type"] == "frequency"
    assert [m["frequency_hz"] for m in freq["modes"]] == [100.0, 400.0, 900.0]
    assert freq["cumulative_mass_participation"]["y"] > 0.6
    assert freq["mesh"]["adaptive"] == "none"

    await adapter.create_study("B", "buckling", modes=2)
    await adapter.add_fixture(["mock:1"])
    await adapter.add_load([[10.0, 5.0, 5.0]], "force", 1000.0)
    await adapter.run_study()
    buck = (await adapter.get_study_results()).data
    assert buck["critical_load_factor"] == 40.0
    assert [m["load_factor"] for m in buck["modes"]] == [40.0, 160.0]

    await adapter.create_study("S")
    await adapter.add_fixture(["mock:1"])
    await adapter.add_load([[10.0, 5.0, 5.0]], "force", 1000.0)
    await adapter.run_study()
    static = (await adapter.get_study_results()).data
    assert static["study_type"] == "static" and "modes" not in static


async def _assembly() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    await adapter.insert_component("C:/parts/a.sldprt")
    await adapter.insert_component("C:/parts/b.sldprt", 50, 0, 0)
    return adapter


@pytest.mark.asyncio
async def test_an_assembly_study_names_faces_by_component() -> None:
    adapter = await _assembly()
    listed = await adapter.list_faces(component="component-1")
    face = listed.data["faces"][0]
    assert face["component"] == "component-1" and face["face_id"] is None
    point = face["point_on_face_mm"]

    created = await adapter.create_study("Joint")
    assert created.data["material"] == "per component"
    every = await adapter.set_study_material("AISI 1020")
    assert every.data["components"] == ["component-1", "component-2"]
    one = await adapter.set_study_material("6061-T6 (SS)", component="component-2")
    assert one.data["components"] == ["component-2"]
    fixed = await adapter.add_fixture([{"component": "component-1", "point_mm": point}])
    assert fixed.is_success, fixed.error
    assert fixed.data["faces"][0]["component"] == "component-1"
    assert "face_id" not in fixed.data["faces"][0]
    load = await adapter.add_load(
        [{"component": "component-2", "point_mm": point}], "force", 100.0
    )
    assert load.is_success, load.error
    assert (await adapter.run_study()).is_success
    entry = (await adapter.list_studies()).data["studies"][0]
    assert entry["material"] == "per component"


@pytest.mark.asyncio
async def test_assembly_study_errors() -> None:
    adapter = await _assembly()
    await adapter.create_study("Joint")
    for faces, fragment in (
        ([[0.0, 0.0, 0.0]], "has no component"),
        ([{"component": "nope-1", "point_mm": [0, 0, 0]}], "Component(s) not found"),
        ([{"component": "component-1", "point_mm": [500, 500, 500]}], "no face of"),
    ):
        result = await adapter.add_fixture(faces)
        assert fragment in (result.error or ""), fragment
    assert "Component(s) not found" in (
        (await adapter.list_faces(component="nope-1")).error or ""
    )
    for args, kwargs, fragment in (
        (("Unobtainium",), {}, "not found"),
        (("AISI 1020",), {"component": "nope-1"}, "Component(s) not found"),
    ):
        result = await adapter.set_study_material(*args, **kwargs)
        assert fragment in (result.error or ""), fragment

    part = await _block()
    await part.create_study("S")
    on_part = await part.set_study_material("AISI 1020", component="component-1")
    assert "component applies to an assembly" in (on_part.error or "")
    listed = await part.list_faces(component="component-1")
    assert "component applies to an assembly" in (listed.error or "")
    comp = await part.add_fixture([{"component": "component-1", "point_mm": [0, 0, 0]}])
    assert "names a component" in (comp.error or "")


@pytest.mark.asyncio
async def test_contact_sets_on_an_assembly() -> None:
    adapter = await _assembly()
    point = (await adapter.list_faces(component="component-1")).data["faces"][0][
        "point_on_face_mm"
    ]
    a = [{"component": "component-1", "point_mm": point}]
    b = [{"component": "component-2", "point_mm": point}]
    await adapter.create_study("Joint")

    added = await adapter.add_contact_set(a, b)
    free = await adapter.add_contact_set(a, b, "free", study="Joint")

    assert added.is_success, added.error
    assert (added.data["name"], added.data["contact_type"]) == (
        "Contact Set-1",
        "no_penetration",
    )
    assert added.data["faces_a"][0]["component"] == "component-1"
    assert (free.data["contact_type"], free.data["contact_set_count"]) == ("free", 2)
    assert (await adapter.list_studies()).data["studies"][0]["contact_set_count"] == 2

    for args, fragment in (
        ((a, b, "glued"), "contact_type must be one of"),
        (([], b), "faces"),
        ((a, a), "a contact set joins two components"),
        (([[0, 0, 0]], b), "has no component"),
        (([{"component": "nope-1", "point_mm": point}], b), "Component(s) not found"),
        ((a, [{"component": "component-2", "point_mm": [500, 500, 500]}]), "no face"),
    ):
        result = await adapter.add_contact_set(*args)
        assert fragment in (result.error or ""), fragment
    missing = await adapter.add_contact_set(a, b, study="Nope")
    assert "No study named" in (missing.error or "")

    await adapter.create_study("Freq", "frequency")
    refused = await adapter.add_contact_set(a, b)
    assert "takes bonded contact sets only" in (refused.error or "")
    assert (await adapter.add_contact_set(a, b, "bonded")).is_success


@pytest.mark.asyncio
async def test_contact_sets_need_an_assembly() -> None:
    part = await _block()
    await part.create_study("S")
    face = {"component": "component-1", "point_mm": [0, 0, 0]}
    on_part = await part.add_contact_set([face], [face])
    assert "contacts and connectors join components" in (on_part.error or "")
    assert "contact_set_count" not in (await part.list_studies()).data["studies"][0]
    empty = MockSolidWorksAdapter({})
    await empty.connect()
    assert (await empty.add_contact_set([face], [face])).error == "No active model"


@pytest.mark.asyncio
async def test_the_mock_runs_the_bolted_joint() -> None:
    adapter = await _assembly()
    point = (await adapter.list_faces(component="component-1")).data["faces"][0][
        "point_on_face_mm"
    ]
    a = {"component": "component-1", "point_mm": point}
    b = {"component": "component-2", "point_mm": point}
    await adapter.create_study("Joint")
    refused = await adapter.add_bolt_connector(b, a, 10)
    assert "no contact set between component-2 and component-1" in (refused.error or "")
    assert (await adapter.add_contact_set([a], [b])).is_success

    bolt = await adapter.add_bolt_connector(b, a, 10, preload_n=5)
    pin = await adapter.add_pin_connector([a], [b], keyed=True)
    await adapter.add_fixture([a])
    await adapter.add_load([b], "force", 1000.0)
    assert (await adapter.run_study()).is_success
    data = (await adapter.get_study_results()).data

    assert bolt.is_success, bolt.error
    assert (bolt.data["name"], bolt.data["head_diameter_mm"]) == (
        "Bolt Connector-1",
        15.0,
    )
    assert (pin.data["name"], pin.data["keyed"]) == ("Pin Connector-1", True)
    forces = {f["type"]: f for f in data["connector_forces"]}
    assert (forces["bolt"]["axial_n"], forces["pin"]["shear_n"]) == (1000.0, 1000.0)
    entry = (await adapter.list_studies()).data["studies"][0]
    assert (entry["connector_count"], entry["load_count"]) == (2, 1)


@pytest.mark.asyncio
async def test_mock_connector_errors() -> None:
    adapter = await _assembly()
    point = (await adapter.list_faces(component="component-1")).data["faces"][0][
        "point_on_face_mm"
    ]
    a = {"component": "component-1", "point_mm": point}
    b = {"component": "component-2", "point_mm": point}
    far = {"component": "component-2", "point_mm": [500, 500, 500]}
    await adapter.create_study("Joint")
    await adapter.add_contact_set([a], [b])
    for call, fragment in (
        (adapter.add_bolt_connector(a, a, 10), "a bolt joins two components"),
        (adapter.add_bolt_connector(a, far, 10), "no face of"),
        (adapter.add_bolt_connector(a, b, 10, study="Nope"), "No study named"),
        (adapter.add_pin_connector([], [b]), "faces"),
        (adapter.add_pin_connector([a], [a]), "a pin joins two components"),
        (adapter.add_pin_connector([far], [a]), "no face of"),
        (adapter.add_pin_connector([a], [far]), "no face of"),
        (adapter.add_pin_connector([a], [b], study="Nope"), "No study named"),
    ):
        result = await call
        assert fragment in (result.error or ""), fragment
    part = await _block()
    await part.create_study("S")
    on_part = await part.add_pin_connector([a], [b])
    assert "contacts and connectors join components" in (on_part.error or "")
    assert "connector_count" not in (await part.list_studies()).data["studies"][0]
    empty = MockSolidWorksAdapter({})
    await empty.connect()
    assert (await empty.add_bolt_connector(a, b, 10)).error == "No active model"


@pytest.mark.asyncio
async def test_a_material_never_costs_an_empty_study_its_settings() -> None:
    """As in SolidWorks, where the empty study is made again to take it."""
    adapter = await _block()
    await adapter.create_study("S")
    await adapter.mesh_study()
    fresh = await adapter.set_study_material("AISI 1020")
    unmeshed = (await adapter.list_studies()).data["studies"][0]
    control = await adapter.add_mesh_control(["mock:1"], element_size_mm=0.5)
    refused = await adapter.set_study_material("ABS")
    kept = await adapter.get_material()
    await adapter.add_fixture(["mock:1"])
    fixed = await adapter.set_study_material("ABS")

    assert fresh.data["study_recreated"] is True
    assert not unmeshed["meshed"]
    assert control.is_success
    assert "would remove its mesh controls. Nothing was changed" in (
        refused.error or ""
    )
    assert kept.data["material"] == "AISI 1020"  # the part's is left alone too
    assert fixed.is_success and fixed.data["study_recreated"] is False


@pytest.mark.asyncio
async def test_results_after_a_dimension_change_are_refused() -> None:
    adapter = await _block()
    await adapter.create_study("S")
    await adapter.set_study_material("AISI 1020")
    await adapter.add_fixture(["mock:1"])
    await adapter.add_load([[10.0, 5.0, 5.0]], "force", 1000)
    await adapter.run_study()
    fresh = await adapter.get_study_results()
    listed = await adapter.list_studies()
    await adapter.set_dimension("D1@Boss-Extrude1", 12.5)
    stale = await adapter.get_study_results()
    probed = await adapter.probe_study_results([[5.0, 5.0, 5.0]])
    relisted = await adapter.list_studies()
    await adapter.run_study()
    again = await adapter.probe_study_results([[5.0, 5.0, 5.0]])

    assert fresh.data["geometry_since_solve"] == "unchanged"
    assert listed.data["studies"][0]["geometry_since_solve"] == "unchanged"
    assert "Study 'S' results are out of date" in (stale.error or "")
    assert "Study 'S' results are out of date" in (probed.error or "")
    assert relisted.data["studies"][0]["geometry_since_solve"] == "changed"
    assert again.data["geometry_since_solve"] == "unchanged"
