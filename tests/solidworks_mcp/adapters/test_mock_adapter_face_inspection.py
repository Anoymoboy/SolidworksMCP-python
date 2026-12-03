"""Mock-adapter parity for list_faces / resolve_face_id (add-list-faces)."""

from __future__ import annotations

import math

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_FIELDS = {
    "index",
    "face_id",
    "body_index",
    "surface",
    "area_mm2",
    "box_mm",
    "point_on_face_mm",
    "point_source",
    "loop_count",
    "edge_count",
    "adjacent_faces",
}


async def _block(hole: bool) -> MockSolidWorksAdapter:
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
async def test_plain_block_has_six_planes() -> None:
    adapter = await _block(hole=False)

    result = await adapter.list_faces()

    assert result.is_success
    data = result.data
    assert data["face_count"] == 6 and data["returned"] == 6 and not data["truncated"]
    assert all(f["surface"] == "plane" and f["loop_count"] == 1 for f in data["faces"])
    for face in data["faces"]:
        assert _FIELDS <= set(face)
        assert (
            len(face["adjacent_faces"]) == 4
        )  # every face but itself and its opposite
    assert data["groups"] == []  # six different outward normals


@pytest.mark.asyncio
async def test_drilled_block_has_an_internal_hole_and_ring_faces() -> None:
    adapter = await _block(hole=True)

    data = (await adapter.list_faces()).data

    hole = data["faces"][6]
    assert hole["surface"] == "cylinder" and hole["convexity"] == "internal"
    assert hole["radius_mm"] == 2.0 and hole["axis"] == [0.0, 0.0, 1.0]
    assert hole["adjacent_faces"] == [4, 5]  # the +Z and -Z rings
    rings = [
        f for f in data["faces"] if f["loop_count"] == 2 and f["surface"] == "plane"
    ]
    assert [f["normal"][2] for f in rings] == [1.0, -1.0]
    for ring in rings:
        assert ring["area_mm2"] == pytest.approx(100 - math.pi * 4, abs=1e-3)
        assert ring["point_on_face_mm"][:2] == [8.0, 8.0]  # on material, not the hole
        assert 6 in ring["adjacent_faces"]


@pytest.mark.asyncio
async def test_filters_limit_and_adjacency_over_returned_faces() -> None:
    adapter = await _block(hole=True)

    only_holes = (await adapter.list_faces(["CYLINDER"])).data
    assert [f["face_id"] for f in only_holes["faces"]] == ["mock:6"]
    assert only_holes["faces"][0]["adjacent_faces"] == []

    big = (await adapter.list_faces(min_area_mm2=99.0, limit=2)).data
    # four 100 mm2 sides and the 125.7 mm2 hole wall; the rings are 87.4 mm2
    assert big["face_count"] == 5 and big["returned"] == 2 and big["truncated"]
    assert [f["index"] for f in big["faces"]] == [0, 1]
    assert big["faces"][0]["adjacent_faces"] == []  # +X and -X are opposite


@pytest.mark.asyncio
async def test_groups_on_a_filtered_listing() -> None:
    adapter = await _block(hole=False)

    data = (await adapter.list_faces(["plane"])).data

    assert data["groups"] == []
    assert {f["face_id"] for f in data["faces"]} == {f"mock:{i}" for i in range(6)}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kwargs", "fragment"),
    [
        ({"surface_type": ["blob"]}, "Unknown surface_type"),
        ({"min_area_mm2": -1.0}, "min_area_mm2"),
        ({"limit": 0}, "limit"),
    ],
)
async def test_invalid_input_is_an_error(kwargs: dict, fragment: str) -> None:
    adapter = await _block(hole=False)

    result = await adapter.list_faces(**kwargs)

    assert not result.is_success and fragment in (result.error or "")


@pytest.mark.asyncio
async def test_no_document_and_assembly_are_errors() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert (await adapter.list_faces()).error == "No active model"
    assert (await adapter.resolve_face_id("mock:0")).error == "No active model"

    await adapter.create_assembly()
    result = await adapter.list_faces()
    assert "On an assembly, give component" in (result.error or "")
    await adapter.create_drawing()
    drawing = await adapter.list_faces()
    assert "requires an active part or assembly" in (drawing.error or "")


@pytest.mark.asyncio
async def test_resolve_face_id_round_trip() -> None:
    adapter = await _block(hole=True)
    listed = (await adapter.list_faces()).data["faces"][6]

    result = await adapter.resolve_face_id(listed["face_id"])

    assert result.is_success
    assert result.data["face_id"] == "mock:6"
    assert result.data["convexity"] == "internal"
    assert "index" not in result.data and "adjacent_faces" not in result.data


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["pr1:abc", "mock:", "mock:x", 7])
async def test_resolve_rejects_foreign_ids(bad: object) -> None:
    adapter = await _block(hole=False)

    result = await adapter.resolve_face_id(bad)  # type: ignore[arg-type]

    assert not result.is_success and "not a face_id" in (result.error or "")


@pytest.mark.asyncio
async def test_resolve_a_face_that_does_not_exist() -> None:
    adapter = await _block(hole=False)  # no hole, so mock:6 is gone

    result = await adapter.resolve_face_id("mock:6")

    assert not result.is_success and "no longer exists" in (result.error or "")
