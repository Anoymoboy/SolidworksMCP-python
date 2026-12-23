"""Mock-adapter parity for set_study_beams (add-beam-simulation, phase A)."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_SQUARE = ("ansi inch", "square tube", "2 x 2 x 0.25")
_MEMBER = "square tube 2 x 2 x 0.25(1)"


async def _frame() -> MockSolidWorksAdapter:
    """Two members (1000 mm along X, 800 mm up Y from its end) and a study."""
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    await adapter.create_3d_sketch()
    await adapter.add_3d_line([0, 0, 0], [1000, 0, 0])
    await adapter.add_3d_line([1000, 0, 0], [1000, 800, 0])
    await adapter.exit_sketch()
    member = await adapter.add_structural_member(
        "3DSketch1", *_SQUARE, [{"segments": ["Line1"]}, {"segments": ["Line2"]}]
    )
    assert member.is_success, member.error
    assert (await adapter.create_study("Frame")).is_success
    return adapter


def _elements(data: dict) -> dict[str, str]:
    return {row["name"]: row["element"] for row in data["bodies"]}


@pytest.mark.asyncio
async def test_members_are_beams_and_the_block_stays_solid() -> None:
    adapter = await _frame()
    result = await adapter.set_study_beams()
    assert result.is_success, result.error
    data = result.data
    assert _elements(data) == {
        f"{_MEMBER}[1]": "beam",
        f"{_MEMBER}[2]": "beam",
        "Boss-Extrude1": "solid",
    }
    assert data["bodies"][0]["study_body"] == f"SolidBody 1({_MEMBER}[1])"
    assert data["bodies"][0]["torsional_constant_mm4"] == 257975.586
    assert data["changed"] == []
    assert data["beam_count"] == 2
    assert data["body_treatment"] == "mixed"
    assert data["joints_recalculated"] is True


@pytest.mark.asyncio
async def test_a_material_never_costs_a_study_its_trusses() -> None:
    adapter = await _frame()
    await adapter.set_study_beams()  # what a new study has anyway
    assert (await adapter.set_study_material("AISI 1020")).is_success
    await adapter.set_study_beams([f"{_MEMBER}[2]"], "truss")

    refused = await adapter.set_study_material("ABS")
    kept = await adapter.set_study_beams([f"{_MEMBER}[2]"], "truss")

    assert "would remove its beam settings. Nothing was changed" in (
        refused.error or ""
    )
    assert kept.data["changed"] == []  # still a truss
    assert (await adapter.get_material()).data["material"] == "AISI 1020"


@pytest.mark.asyncio
async def test_truss_by_name_section_values_and_back_to_solid() -> None:
    adapter = await _frame()
    truss = await adapter.set_study_beams(
        [f"{_MEMBER}[2]", f"SolidBody 2({_MEMBER}[2])"], "truss", 27800, 1, 1
    )
    row = truss.data["bodies"][1]
    assert (row["element"], row["torsional_constant_mm4"]) == ("truss", 27800.0)
    assert truss.data["changed"] == [f"{_MEMBER}[2]"]
    solid = await adapter.set_study_beams([[500, 0, 0]], "solid")
    assert solid.data["changed"] == [f"{_MEMBER}[1]"]
    again = await adapter.set_study_beams([[500, 10, 0]], "solid")
    assert again.data["changed"] == []
    back = await adapter.set_study_beams()  # 'all': every member a beam again
    assert back.data["changed"] == [f"{_MEMBER}[1]", f"{_MEMBER}[2]"]
    assert back.data["bodies"][0]["torsional_constant_mm4"] == 257975.586
    same = await adapter.set_study_beams([f"{_MEMBER}[1]"])
    assert same.data["changed"] == []


@pytest.mark.asyncio
async def test_the_block_by_a_point_on_its_face() -> None:
    adapter = await _frame()
    face = adapter._mock_block_faces()[0]["point_on_face_mm"]
    data = (await adapter.set_study_beams([face])).data
    assert data["changed"] == ["Boss-Extrude1"]
    assert data["body_treatment"] == "beam"
    all_solid = await adapter.set_study_beams("all", "solid")
    assert all_solid.data["body_treatment"] == "solid"
    assert all_solid.data["joints_recalculated"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("args", "fragment"),
    [
        ((["gone"],), "'gone' is not a body of the study"),
        (([[5000, 5000, 5000]],), "is on no body"),
        (("all", "shell"), "element must be"),
        (("all", "solid", 10.0), "not to element 'solid'"),
        (([[1, 2]],), "must be a body name or a point"),
    ],
)
async def test_errors_change_nothing(args: tuple, fragment: str) -> None:
    adapter = await _frame()
    result = await adapter.set_study_beams(*args)
    assert fragment in (result.error or "")
    data = (await adapter.set_study_beams()).data
    assert data["changed"] == []


@pytest.mark.asyncio
async def test_needs_a_part_and_a_study() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert (await adapter.set_study_beams()).error == "No active model"
    await adapter.create_part()
    assert "call create_study first" in (await adapter.set_study_beams()).error
    await adapter.create_assembly()
    assert "requires an active part" in (await adapter.set_study_beams()).error


# ---- beam loads, beam faces and gravity --------------------------------------


@pytest.mark.asyncio
async def test_a_per_length_load_is_newtons_per_metre_times_each_length() -> None:
    adapter = await _frame()
    result = await adapter.add_load(
        None, "force", 2000, "Top Plane", True, None, "all", True
    )
    assert result.is_success, result.error
    rows = result.data["beams"]
    assert [(r["name"], r["length_mm"]) for r in rows] == [
        (f"{_MEMBER}[1]", 1000.0),
        (f"{_MEMBER}[2]", 800.0),
    ]
    assert result.data["applied_total_n"] == 3600.0
    total = await adapter.add_load(
        None, "force", 50, "Top Plane", False, None, [[500, 0, 0], f"{_MEMBER}[1]"]
    )
    assert total.data["applied_total_n"] == 50.0
    assert total.data["name"] == "Force-3"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("beams", "fragment"),
    [
        (["gone"], "'gone' is not a body of the study"),
        ([[5000, 5000, 5000]], "is on no body"),
        (["Boss-Extrude1"], "is not a beam in study 'Frame'"),
    ],
)
async def test_beam_load_errors(beams: list, fragment: str) -> None:
    adapter = await _frame()
    result = await adapter.add_load(None, "force", 1, "Top Plane", False, None, beams)
    assert fragment in (result.error or "")


@pytest.mark.asyncio
async def test_beam_loads_need_beams_and_valid_targets() -> None:
    adapter = await _frame()
    await adapter.set_study_beams("all", "solid")
    result = await adapter.add_load(None, "force", 1, "Top Plane", False, None, "all")
    assert "has no beams; call set_study_beams" in result.error
    both = await adapter.add_load(
        ["mock:0"], "force", 1, "Top Plane", False, None, "all"
    )
    assert "not both" in both.error


@pytest.mark.asyncio
async def test_faces_on_a_beam_are_refused_and_the_block_still_works() -> None:
    adapter = await _frame()
    refused = await adapter.add_fixture([[500, 0, 0]])
    assert "which the study treats as a beam" in refused.error
    load = await adapter.add_load([[500, 0, 0], "mock:0"], "force", 5, "Top Plane")
    assert "which the study treats as a beam" in load.error
    far = await adapter.add_fixture([[5000, 5000, 5000]])
    assert "is not a face of the active part" in far.error
    face = adapter._mock_block_faces()[0]["point_on_face_mm"]
    assert (await adapter.add_fixture([face])).is_success
    await adapter.set_study_beams([[500, 0, 0]], "solid")
    solid = await adapter.add_fixture([[500, 0, 0]])
    assert "is not a face of the active part" in solid.error


@pytest.mark.asyncio
async def test_gravity_is_added_then_replaced() -> None:
    adapter = await _frame()
    first = await adapter.add_gravity()
    assert first.data["vector_m_s2"] == [0.0, 0.0, -9.81]
    assert first.data["replaced"] is False
    second = await adapter.add_gravity("Front Plane", True, 1.62)
    assert second.data["vector_m_s2"] == [0.0, 0.0, 1.62]
    assert second.data["replaced"] is True
    entry, _ = adapter._mock_study(None)
    assert [load["kind"] for load in entry["loads"]] == ["gravity"]
    face = adapter._mock_block_faces()[0]["point_on_face_mm"]
    await adapter.add_fixture([face])
    assert (await adapter.set_material("AISI 1020")).is_success
    assert (await adapter.run_study()).is_success  # gravity counts as a load


@pytest.mark.asyncio
async def test_gravity_errors() -> None:
    adapter = await _frame()
    assert (
        "acceleration_m_s2 must be"
        in (await adapter.add_gravity(acceleration_m_s2=-1)).error
    )
    assert "plane's name" in (await adapter.add_gravity("normal")).error
    assert "No reference plane named 'X'" in (await adapter.add_gravity("X")).error
    bare = MockSolidWorksAdapter({})
    await bare.connect()
    assert (await bare.add_gravity()).error == "No active model"
    await bare.create_part()
    assert "call create_study first" in (await bare.add_gravity()).error


# ---- beam results and listing -------------------------------------------------


async def _solved_frame() -> MockSolidWorksAdapter:
    adapter = await _frame()
    face = adapter._mock_block_faces()[0]["point_on_face_mm"]
    assert (await adapter.add_fixture([face])).is_success
    assert (await adapter.add_load([face], "force", 100, "Top Plane")).is_success
    assert (await adapter.set_material("AISI 1020")).is_success
    assert (await adapter.run_study()).is_success
    return adapter


@pytest.mark.asyncio
async def test_results_and_listing_of_a_mixed_frame() -> None:
    adapter = await _solved_frame()
    data = (await adapter.get_study_results()).data
    assert (data["body_treatment"], data["beam_count"]) == ("mixed", 2)
    assert data["von_mises_scope"] == "solid bodies"
    assert data["beam_stress_mpa"]["worst_case"]["max"]["value"] == 1.0
    listed = (await adapter.list_studies()).data["studies"][0]
    assert (listed["body_treatment"], listed["beam_count"]) == ("mixed", 2)


@pytest.mark.asyncio
async def test_a_frame_of_beams_only_and_one_of_solids_only() -> None:
    adapter = await _solved_frame()
    face = adapter._mock_block_faces()[0]["point_on_face_mm"]
    await adapter.set_study_beams([face])  # the block a beam too
    await adapter.run_study()
    data = (await adapter.get_study_results()).data
    assert data["body_treatment"] == "beam"
    assert "von_mises_mpa" not in data
    await adapter.set_study_beams("all", "solid")
    await adapter.run_study()
    plain = (await adapter.get_study_results()).data
    assert "beam_stress_mpa" not in plain
    listed = (await adapter.list_studies()).data["studies"][0]
    assert listed["body_treatment"] == "solid" and "beam_count" not in listed
