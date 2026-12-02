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
