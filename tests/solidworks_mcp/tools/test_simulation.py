"""The simulation tools on the mock adapter (add-static-simulation)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.simulation import (
    AddBoltConnectorInput,
    AddContactSetInput,
    AddFixtureInput,
    AddLoadInput,
    AddPinConnectorInput,
    AddRemoteLoadInput,
    CreateSolidCopyInput,
    CreateStudyInput,
    MeshStudyInput,
    StudyResultsInput,
    register_simulation_tools,
)


async def _tools(mcp_server: Any) -> dict[str, Any]:
    return {t.name: t.fn for t in await mcp_server.list_tools()}


async def _block(adapter: Any) -> None:
    await adapter.create_part()
    await adapter.create_sketch("Front")
    await adapter.add_rectangle(0, 0, 10, 10)
    await adapter.exit_sketch()
    await adapter.create_extrusion(ExtrusionParameters(depth=10))


def test_inputs_validate() -> None:
    assert CreateStudyInput(name=" S ").name == "S"
    assert AddFixtureInput(faces=["mock:0", [0, 1, 2]]).faces == [
        "mock:0",
        [0.0, 1.0, 2.0],
    ]
    load = AddLoadInput(
        faces=["mock:0"], load_type="Pressure", value=2, direction="NORMAL"
    )
    assert (load.load_type, load.direction) == ("pressure", "normal")
    assert MeshStudyInput(quality="Draft").quality == "draft"
    assert MeshStudyInput(mesher="Standard").mesher == "standard"
    assert CreateStudyInput(name="S", adaptive="H").adaptive == "h"
    assert CreateStudyInput(name="S", study_type="Frequency").modes == 5
    assert CreateStudyInput(name="S", study_type="buckling", modes=3).modes == 3
    assert CreateStudyInput(name="S").modes is None
    assert (
        AddFixtureInput(faces=["mock:6"], fixture_type="Hinge").fixture_type == "hinge"
    )
    remote = AddRemoteLoadInput(
        faces=["mock:0"],
        force_n=[10, 10, 10],
        location_mm=[50, -50, 50],
        connection="Distributed",
    )
    assert remote.connection == "distributed" and remote.location_mm == [
        50.0,
        -50.0,
        50.0,
    ]
    assert CreateSolidCopyInput().output_path is None
    for model, kwargs, fragment in (
        (CreateStudyInput, {"name": " "}, "study name"),
        (CreateStudyInput, {"name": "S", "study_type": "nonlinear"}, "study_type"),
        (AddFixtureInput, {"faces": []}, "non-empty"),
        (
            AddFixtureInput,
            {"faces": ["mock:0"], "fixture_type": "cyclic"},
            "fixture_type",
        ),
        (
            AddLoadInput,
            {"faces": ["mock:0"], "load_type": "force", "value": 0},
            "positive",
        ),
        (MeshStudyInput, {"element_size_mm": -1}, "element_size_mm"),
        (MeshStudyInput, {"mesher": "tet"}, "mesher"),
        (CreateStudyInput, {"name": "S", "adaptive": "p"}, "adaptive"),
        (CreateStudyInput, {"name": "S", "modes": 2}, "modes applies to"),
        (
            CreateStudyInput,
            {"name": "S", "study_type": "frequency", "modes": 0},
            "modes must be",
        ),
        (
            CreateStudyInput,
            {"name": "S", "study_type": "buckling", "adaptive": "h"},
            "adaptive applies to static",
        ),
        (
            AddRemoteLoadInput,
            {
                "faces": ["mock:0"],
                "force_n": [0, 0, 0],
                "location_mm": [0, 0, 0],
                "connection": "rigid",
            },
            "zero",
        ),
        (
            AddRemoteLoadInput,
            {
                "faces": ["mock:0"],
                "force_n": [1, 0, 0],
                "location_mm": [0, 0, 0],
                "connection": "glued",
            },
            "connection",
        ),
    ):
        with pytest.raises(ValueError, match=fragment):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_workflow_through_the_tools(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    assert await register_simulation_tools(mcp_server, mock_adapter, mock_config) == 37
    tools = await _tools(mcp_server)
    await _block(mock_adapter)

    created = await tools["create_study"]({"name": "Static 1"})
    assert created["message"] == "Created static study 'Static 1'"
    material = await tools["set_study_material"]({"material_name": "AISI 1020"})
    assert material["message"] == "Study 'Static 1' uses AISI 1020 (E = 200000.0 MPa)"
    fixed = await tools["add_fixture"]({"faces": ["mock:1"]})
    assert fixed["message"] == "Fixed 1 face(s) (plane)"
    pinned = await tools["add_fixture"](
        {"faces": ["mock:1"], "fixture_type": "immovable"}
    )
    assert pinned["message"] == "Made immovable 1 face(s) (plane)"
    # numbered per label, as SOLIDWORKS does
    assert pinned["data"]["name"] == "Immovable-1"
    load = await tools["add_load"](
        {"faces": ["mock:0"], "load_type": "force", "value": 1000}
    )
    assert load["message"] == "Added a 1000.0 N force on 1 face(s) (plane)"
    meshed = await tools["mesh_study"]()
    assert meshed["message"].startswith("Meshed ") and "(high)" in meshed["message"]
    listed = await tools["list_studies"]()
    assert listed["message"] == "1 study(ies); active: Static 1"
    run = await tools["run_study"]()
    assert run["message"].startswith("Solved 'Static 1' in ")
    assert "meshed with the defaults" not in run["message"]
    results = await tools["get_study_results"]()
    assert results["message"] == "Max displacement 0.0005 mm; max von Mises 10.0 MPa"
    assert "execution_time" in results
    skipped = await tools["get_study_results"]({"reactions": False})
    assert skipped["data"]["reaction_force_n"] is None
    compared = await tools["get_study_results"]({"strength_mpa": 100})
    fos = compared["data"]["factor_of_safety"]
    assert fos["min"] == results["data"]["factor_of_safety"]["min"]
    assert fos["against_strength"] == {
        "strength_mpa": 100,
        "basis": "custom",
        "von_mises_max_mpa": 10,
        "min": 10,
    }
    assert "against_ultimate" not in fos


def test_strength_input() -> None:
    for value in (0, -1, True, float("inf"), float("nan")):
        with pytest.raises(ValueError):
            StudyResultsInput(strength_mpa=value)
    with pytest.raises(ValueError):
        StudyResultsInput(strength_basis="unknown")


@pytest.mark.asyncio
async def test_strength_without_yield(
    mcp_server: Any, mock_adapter: Any, mock_config: Any
) -> None:
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await _block(mock_adapter)
    await mock_adapter.create_study("Plastic")
    await mock_adapter.set_study_material("ABS")
    await mock_adapter.add_fixture(["mock:1"])
    await mock_adapter.add_load(["mock:0"], "force", 300)
    await mock_adapter.run_study()
    read = tools["get_study_results"]
    fos = (await read())["data"]["factor_of_safety"]
    assert fos["min"] is None and "no yield strength" in fos["reason"]
    assert "strength_mpa" in fos["reason"] and "against_ultimate" not in fos

    custom = await mock_adapter.create_material(
        "Resin", {"density_kg_m3": 1100, "tensile_strength_mpa": 50}
    )
    assert custom.is_success
    await mock_adapter.run_study()
    automatic = (await read())["data"]["factor_of_safety"]
    assert automatic["min"] is None
    assert automatic["against_ultimate"] == {
        "strength_mpa": 50,
        "basis": "ultimate",
        "von_mises_max_mpa": 3,
        "min": 16.6667,
    }
    compared = await read({"strength_mpa": 40, "strength_basis": "yield"})
    fos = compared["data"]["factor_of_safety"]
    assert fos["against_ultimate"] == automatic["against_ultimate"]
    assert fos["against_strength"]["basis"] == "yield"
    assert fos["against_strength"]["min"] == 13.3333
    assert "reason" not in fos


def test_component_strengths() -> None:
    from solidworks_mcp.tools.simulation import _compare_strength

    data = {
        "factor_of_safety": {"min": None},
        "von_mises_mpa": {"max": {"value": 30}},
        "component_stress": [
            {"von_mises_max_mpa": {"value": 30}},
            {"von_mises_max_mpa": {"value": 20}},
            {"von_mises_max_mpa": {"value": 0}},
            {"von_mises_max_mpa": None},
        ],
    }
    _compare_strength(data, StudyResultsInput(strength_mpa=100))
    assert [c["factor_of_safety"] for c in data["component_stress"]] == [
        3.3333,
        5,
        None,
        None,
    ]
    data["von_mises_mpa"]["max"]["value"] = 0
    _compare_strength(data, StudyResultsInput(strength_mpa=100))
    assert data["factor_of_safety"]["against_strength"]["min"] is None


@pytest.mark.asyncio
async def test_frequency_and_buckling_setup_through_the_tools(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await _block(mock_adapter)

    created = await tools["create_study"](
        {"name": "Modes", "study_type": "frequency", "modes": 6}
    )
    assert created["message"] == "Created frequency study 'Modes' (6 mode(s))"
    assert created["data"]["modes"] == 6
    await tools["set_study_material"]({"material_name": "AISI 1020"})
    await tools["add_fixture"]({"faces": ["mock:1"]})
    assert (await tools["run_study"]())["status"] == "success"  # no load needed
    load = await tools["add_load"](
        {"faces": ["mock:0"], "load_type": "force", "value": 1000}
    )
    assert load["message"].endswith(
        "compression lowers its natural frequencies and tension raises them."
    )
    entry = (await tools["list_studies"]())["data"]["studies"][0]
    assert (entry["study_type"], entry["modes"]) == ("frequency", 6)

    buckling = await tools["create_study"]({"name": "Buck", "study_type": "buckling"})
    assert buckling["message"] == "Created buckling study 'Buck' (1 mode(s))"
    await tools["add_fixture"]({"faces": ["mock:1"]})
    refused = await tools["run_study"]()
    assert refused["status"] == "error" and "a load (add_load)" in refused["message"]


@pytest.mark.asyncio
async def test_frequency_and_buckling_results_through_the_tools(
    mcp_server, mock_adapter, mock_config, monkeypatch
) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await _block(mock_adapter)
    await tools["create_study"]({"name": "F", "study_type": "frequency", "modes": 2})
    await tools["add_fixture"]({"faces": ["mock:1"]})
    await tools["set_study_material"]({"material_name": "AISI 1020"})
    await tools["run_study"]()
    freq = await tools["get_study_results"]()
    assert freq["message"] == "First natural frequency 100.0 Hz (2 mode(s) found)"

    await tools["create_study"]({"name": "B", "study_type": "buckling"})
    await tools["add_fixture"]({"faces": ["mock:1"]})
    await tools["add_load"]({"faces": ["mock:0"], "load_type": "force", "value": 1000})
    await tools["run_study"]()
    buck = await tools["get_study_results"]()
    assert buck["message"] == (
        "Critical buckling load factor 40.0: the part buckles at 40.0 x the "
        "applied loads"
    )

    async def tension(study: Any = None, reactions: bool = True) -> AdapterResult:
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": "B",
                "study_type": "buckling",
                "modes": [{"mode": 1, "load_factor": -43.19}],
                "critical_load_factor": None,
            },
        )

    monkeypatch.setattr(mock_adapter, "get_study_results", tension)
    negative = await tools["get_study_results"]()
    assert negative["message"] == (
        "No positive buckling load factor (lowest -43.19): the part buckles only "
        "under the reversed loads"
    )


@pytest.mark.asyncio
async def test_c049_through_the_tools(
    mcp_server, mock_adapter, mock_config, tmp_path
) -> None:  # noqa: ANN001
    """The SIM1 sequence on the mock: every step is a tool call."""
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 10, 10)
    await mock_adapter.add_circle(5, 5, 2)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=10))

    copy = await tools["create_solid_copy"](
        {"output_path": str(tmp_path / "SheetMetal1_solid.sldprt")}
    )
    assert copy["message"].startswith("Opened the solid copy ")
    created = await tools["create_study"]({"name": "Q5", "adaptive": "h"})
    assert created["message"] == "Created static study 'Q5' (H-adaptive)"
    await tools["set_study_material"]({"material_name": "AISI 1020"})
    hinge = await tools["add_fixture"]({"faces": ["mock:6"], "fixture_type": "hinge"})
    assert hinge["message"] == "Hinged 1 face(s) (cylinder)"
    roller = await tools["add_fixture"]({"faces": ["mock:2"], "fixture_type": "roller"})
    assert roller["message"] == "Put a roller/slider on 1 face(s) (plane)"
    await tools["add_fixture"]({"faces": ["mock:1"]})
    remote = await tools["add_remote_load"](
        {
            "faces": ["mock:3"],
            "force_n": [10, 10, 10],
            "location_mm": [50, -50, 50],
            "connection": "distributed",
        }
    )
    assert remote["message"] == (
        "Added a distributed remote load [10.0, 10.0, 10.0] N at "
        "[50.0, -50.0, 50.0] mm on 1 face(s) (plane)"
    )
    meshed = await tools["mesh_study"]({"mesher": "standard"})
    assert meshed["data"]["mesher"] == "standard"
    await tools["run_study"]()
    results = await tools["get_study_results"]()
    assert results["data"]["reaction_force_n"] == {"x": -10.0, "y": -10.0, "z": -10.0}
    assert results["data"]["mesh"]["adaptive"] == "h"


@pytest.mark.asyncio
async def test_shell_study_message(mcp_server, mock_config) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    class _ShellAdapter:
        async def create_study(self, *args: Any) -> AdapterResult[dict]:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={"name": "S", "body_treatment": "shell", "shell_count": 1},
            )

    await register_simulation_tools(mcp_server, _ShellAdapter(), mock_config)
    tools = await _tools(mcp_server)
    created = await tools["create_study"]({"name": "S"})
    assert created["message"] == "Created static study 'S' (meshed as a shell)"


@pytest.mark.asyncio
async def test_defaults_mesh_and_errors(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)

    no_part = await tools["create_study"]({"name": "S"})
    assert no_part["status"] == "error" and "No active model" in no_part["message"]

    await _block(mock_adapter)
    await tools["create_study"]({"name": "S"})
    await tools["set_study_material"]({"material_name": "AISI 1020"})
    await tools["add_fixture"]({"faces": ["mock:1"]})
    await tools["add_load"]({"faces": ["mock:0"], "load_type": "pressure", "value": 10})
    run = await tools["run_study"]({"study": "S"})
    assert run["message"].endswith("(meshed with the defaults first)")

    bad = await tools["add_load"](
        {"faces": ["mock:0"], "load_type": "moment", "value": 1}
    )
    assert bad["status"] == "error" and bad["message"].startswith("Invalid input")
    unknown = await tools["get_study_results"]({"study": "Nope"})
    assert unknown["status"] == "error" and "studies: S" in unknown["message"]


@pytest.mark.asyncio
async def test_hints_and_levels(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    by_name = {t.name: t for t in await mcp_server.list_tools()}

    assert by_name["list_studies"].annotations.read_only_hint is True
    assert by_name["get_study_results"].annotations.read_only_hint is True
    assert by_name["add_load"].annotations.read_only_hint is False
    for tool in by_name.values():
        assert "family:simulation" in tool.tags or "simulation" in str(tool.tags)


def test_set_study_beams_input_validates() -> None:
    from solidworks_mcp.tools.simulation import SetStudyBeamsInput

    assert SetStudyBeamsInput().bodies == "all"
    given = SetStudyBeamsInput(bodies=["pipe[1]", [1, 2, 3]], element="Truss")
    assert (given.bodies, given.element) == (["pipe[1]", [1.0, 2.0, 3.0]], "truss")
    for kwargs in (
        {"element": "shell"},
        {"bodies": []},
        {"element": "solid", "shear_factor_y": 1.0},
        {"torsional_constant_mm4": 0},
    ):
        with pytest.raises(ValueError):
            SetStudyBeamsInput(**kwargs)


@pytest.mark.asyncio
async def test_set_study_beams_through_the_tool(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    await mock_adapter.create_3d_sketch()
    await mock_adapter.add_3d_line([0, 0, 0], [1000, 0, 0])
    await mock_adapter.exit_sketch()
    member = await mock_adapter.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line1"]}],
    )
    assert member.is_success, member.error
    await tools["create_study"]({"name": "Frame"})

    held = await tools["set_study_beams"]({})
    assert held["status"] == "success"
    assert held["message"] == "Study 'Frame' holds 1 beam, 1 solid (0 changed)"
    truss = await tools["set_study_beams"](
        {"bodies": [[500, 0, 0]], "element": "truss"}
    )
    assert truss["message"] == "Study 'Frame' holds 1 truss, 1 solid (1 changed)"
    assert "Experimental:" in str(truss)

    missing = await tools["set_study_beams"]({"bodies": ["gone"]})
    assert missing["status"] == "error"
    assert missing["error_type"] == "invalid_input"
    assert "'gone' is not a body of the study" in missing["message"]


def test_add_load_and_gravity_inputs_validate() -> None:
    from solidworks_mcp.tools.simulation import AddGravityInput, AddLoadInput

    faces = AddLoadInput(faces=[[1, 2, 3]], load_type="force", value=5)
    assert (faces.faces, faces.beams) == ([[1.0, 2.0, 3.0]], None)
    on_beams = AddLoadInput(
        beams="all", load_type="force", value=2000, direction="Top Plane"
    )
    assert on_beams.beams == "all" and on_beams.faces is None
    for kwargs in (
        {"load_type": "force", "value": 5},
        {"faces": ["a"], "beams": "all", "load_type": "force", "value": 5},
        {"faces": ["a"], "load_type": "force", "value": 5, "per_length": True},
        {"beams": "all", "load_type": "force", "value": 5},
        {"beams": "all", "load_type": "pressure", "value": 5},
    ):
        with pytest.raises(ValueError):
            AddLoadInput(**kwargs)
    assert AddGravityInput().acceleration_m_s2 == 9.81
    assert AddGravityInput(acceleration_m_s2=1.62).acceleration_m_s2 == 1.62
    with pytest.raises(ValueError):
        AddGravityInput(acceleration_m_s2=0)


@pytest.mark.asyncio
async def test_beam_loads_and_gravity_through_the_tools(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    await mock_adapter.create_3d_sketch()
    await mock_adapter.add_3d_line([0, 0, 0], [1500, 0, 0])
    await mock_adapter.exit_sketch()
    member = await mock_adapter.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line1"]}],
    )
    assert member.is_success, member.error
    await tools["create_study"]({"name": "Frame"})

    load = await tools["add_load"](
        {
            "beams": "all",
            "load_type": "force",
            "value": 2000,
            "direction": "Top Plane",
            "reverse": True,
            "per_length": True,
        }
    )
    assert load["status"] == "success", load
    assert load["message"] == "Added 3000.0 N along 1 beam(s) (2000.0 N/m)"
    assert load["data"]["beams"][0]["length_mm"] == 1500.0

    face = await tools["add_fixture"]({"faces": [[700, 0, 0]]})
    assert face["status"] == "error"
    assert face["error_type"] == "invalid_input"
    assert "treats as a beam" in face["message"]

    gravity = await tools["add_gravity"]({})
    assert gravity["message"] == (
        "Added gravity of 9.81 m/s^2 against Top Plane's normal in 'Frame'"
    )
    assert gravity["data"]["vector_m_s2"] == [0.0, 0.0, -9.81]
    again = await tools["add_gravity"]({"reverse": True, "acceleration_m_s2": 1.62})
    assert again["message"] == (
        "Changed gravity of 1.62 m/s^2 along Top Plane's normal in 'Frame'"
    )


@pytest.mark.asyncio
async def test_beam_results_message(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    await mock_adapter.create_3d_sketch()
    await mock_adapter.add_3d_line([0, 0, 0], [1000, 0, 0])
    await mock_adapter.exit_sketch()
    await mock_adapter.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line1"]}],
    )
    await tools["create_study"]({"name": "Frame"})
    face = mock_adapter._mock_block_faces()[0]["point_on_face_mm"]
    await tools["add_fixture"]({"faces": [face]})
    await tools["add_load"](
        {"faces": [face], "load_type": "force", "value": 100, "direction": "Top Plane"}
    )
    await mock_adapter.set_material("AISI 1020")
    await tools["run_study"]({})
    mixed = await tools["get_study_results"]({})
    assert mixed["message"].endswith(
        "max beam stress (worst case) 1.0 MPa; max von Mises (solid bodies) 1.0 MPa"
    )
    await tools["set_study_beams"]({"bodies": [face]})
    await tools["run_study"]({})
    refused = await tools["get_study_results"]({"strength_mpa": 100})
    assert refused["error_type"] == "invalid_input"
    assert "Beams-only" in refused["message"]
    only = await tools["get_study_results"]({})
    assert only["message"].endswith("max beam stress (worst case) 1.0 MPa")
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    async def unread(study: Any = None, reactions: bool = True) -> AdapterResult:
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"study": "Frame", "beam_stress_mpa": {"worst_case": None}},
        )

    mock_adapter.get_study_results = unread
    unreadable = await tools["get_study_results"]({})
    assert unreadable["message"].endswith("max beam stress (worst case) None MPa")


@pytest.mark.asyncio
async def test_a_contact_set_through_the_tools(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_assembly()
    await mock_adapter.insert_component("C:/parts/a.sldprt")
    await mock_adapter.insert_component("C:/parts/b.sldprt", 50, 0, 0)
    point = (await mock_adapter.list_faces(component="component-1")).data["faces"][0][
        "point_on_face_mm"
    ]
    await tools["create_study"]({"name": "Joint"})

    added = await tools["add_contact_set"](
        {
            "faces_a": [{"component": "component-1", "point_mm": point}],
            "faces_b": [{"component": "component-2", "point_mm": point}],
            "contact_type": "No Penetration",
        }
    )

    assert added["message"] == (
        "Added a no penetration contact set between component-1 and component-2"
    )
    assert added["data"]["contact_set_count"] == 1
    same = await tools["add_contact_set"](
        {
            "faces_a": [{"component": "component-1", "point_mm": point}],
            "faces_b": [{"component": "component-1", "point_mm": point}],
        }
    )
    assert same["status"] == "error" and same["error_type"] == "invalid_input"
    with pytest.raises(ValueError, match="contact_type must be one of"):
        AddContactSetInput(faces_a=["a"], faces_b=["b"], contact_type="glued")


@pytest.mark.asyncio
async def test_connectors_through_the_tools(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_assembly()
    await mock_adapter.insert_component("C:/parts/a.sldprt")
    await mock_adapter.insert_component("C:/parts/b.sldprt", 50, 0, 0)
    point = (await mock_adapter.list_faces(component="component-1")).data["faces"][0][
        "point_on_face_mm"
    ]
    a = {"component": "component-1", "point_mm": point}
    b = {"component": "component-2", "point_mm": point}
    await tools["create_study"]({"name": "Joint"})
    await tools["add_contact_set"]({"faces_a": [a], "faces_b": [b]})

    bolt = await tools["add_bolt_connector"](
        {"head_edge": b, "nut_edge": a, "shank_diameter_mm": 10}
    )
    pin = await tools["add_pin_connector"]({"faces_a": [a], "faces_b": [b]})
    keyed = await tools["add_pin_connector"](
        {"faces_a": [a], "faces_b": [b], "keyed": True}
    )
    await tools["add_fixture"]({"faces": [a]})
    await tools["add_load"]({"faces": [b], "load_type": "force", "value": 1000})
    await tools["run_study"]()
    results = await tools["get_study_results"]()

    assert bolt["message"] == (
        "Added Bolt Connector-1: a 10.0 mm bolt, head on component-2, nut on "
        "component-1"
    )
    assert pin["message"] == "Added Pin Connector-1: a pin"
    assert keyed["message"] == "Added Pin Connector-2: a keyed pin"
    assert results["message"].endswith("; forces in 3 connector(s)")
    with pytest.raises(ValueError, match="a zero preload"):
        AddBoltConnectorInput(
            head_edge=b, nut_edge=a, shank_diameter_mm=10, preload_n=0
        )
    with pytest.raises(ValueError, match="needs point_mm"):
        AddPinConnectorInput(faces_a=[{"component": "x"}], faces_b=[b])


@pytest.mark.asyncio
async def test_run_study_says_when_it_meshed_again(
    mcp_server, mock_adapter, mock_config, monkeypatch
) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    async def run_study(study=None):  # noqa: ANN001, ANN202
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": "S",
                "solve_seconds": 2.5,
                "meshed_with_defaults": True,
                "remeshed_for_new_geometry": True,
            },
        )

    monkeypatch.setattr(mock_adapter, "run_study", run_study)
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)

    run = await tools["run_study"]({"study": "S"})

    assert run["message"] == (
        "Solved 'S' in 2.5 s (meshed again first: the part had changed)"
    )


@pytest.mark.parametrize(
    ("data", "ending"),
    [
        (
            {"remeshed_for_new_geometry": True, "mesh_settings_kept": True},
            "(meshed again with its mesh settings first: the part had changed)",
        ),
        ({"mesh_settings_kept": True}, "(meshed with its mesh settings first)"),
        ({}, "Solved 'S' in 2.5 s"),
    ],
)
@pytest.mark.asyncio
async def test_run_study_says_how_it_meshed(
    mcp_server, mock_adapter, mock_config, monkeypatch, data, ending
) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    async def run_study(study=None):  # noqa: ANN001, ANN202
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"study": "S", "solve_seconds": 2.5, **data},
        )

    monkeypatch.setattr(mock_adapter, "run_study", run_study)
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)

    run = await tools["run_study"]({"study": "S"})

    assert run["message"].endswith(ending)


@pytest.mark.asyncio
async def test_the_message_carries_what_is_not_known_about_the_results(
    mcp_server, mock_adapter, mock_config, monkeypatch
) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    note = "Whether the model changed since is unknown: call run_study"

    async def read(points, study=None):  # noqa: ANN001, ANN202
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "points": [],
                "geometry_since_solve": "unknown",
                "freshness_note": note,
            },
        )

    monkeypatch.setattr(mock_adapter, "probe_study_results", read)
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)

    result = await tools["probe_study_results"]({"points": [[0, 0, 0]]})

    assert result["message"] == f"Read 0 point(s). {note}"


@pytest.mark.asyncio
async def test_outdated_results_are_an_error_that_says_what_to_do(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await _block(mock_adapter)
    await tools["create_study"]({"name": "S"})
    await tools["set_study_material"]({"material_name": "AISI 1020"})
    await tools["add_fixture"]({"faces": ["mock:1"]})
    await tools["add_load"]({"faces": ["mock:0"], "load_type": "force", "value": 10})
    await tools["run_study"]()
    await mock_adapter.set_dimension("D1@Boss-Extrude1", 12.5)

    result = await tools["get_study_results"]()

    assert result["status"] == "error"
    assert result["error_type"] == "results_outdated"
    assert "displacement" not in str(result.get("data"))
