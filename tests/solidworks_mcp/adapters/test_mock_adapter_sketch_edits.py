"""Mock-adapter parity for sketch trim, extend and convert entities."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _sketch() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    await adapter.create_sketch("Top")
    return adapter


def _lengths(result) -> dict[str, float]:  # noqa: ANN001
    return {s["id"]: s["length_mm"] for s in result.data["segments"]}


async def _line(adapter: MockSolidWorksAdapter, *ends: float) -> str:
    return (await adapter.add_line(*ends)).data


@pytest.mark.asyncio
async def test_trims() -> None:
    adapter = await _sketch()
    h = await _line(adapter, 0, 0, 90, 0)
    v1 = await _line(adapter, 30, -10, 30, 10)
    v2 = await _line(adapter, 60, 10, 60, -10)
    lone = await _line(adapter, 0, 50, 20, 50)

    split = await adapter.sketch_trim(h, [45, 0])
    cut = await adapter.sketch_trim(v2, [60, 5])
    deleted = await adapter.sketch_trim(lone, [10, 50])

    assert _lengths(split)[h] == 30.0 and _lengths(split)[v1] == 20.0
    assert len(split.data["added"]) == 1
    assert _lengths(cut)[v2] == 10.0  # cut back to where it meets the right piece
    assert lone not in _lengths(deleted) and deleted.data["removed"] == [lone]


@pytest.mark.asyncio
async def test_corner_and_extend() -> None:
    adapter = await _sketch()
    a = await _line(adapter, 0, 0, 50, 0)
    b = await _line(adapter, 60, 40, 60, 5)
    joined = await adapter.sketch_trim(a, [55, 2], "corner", b)
    wall = await _line(adapter, 100, -10, 100, 30)
    short = await _line(adapter, 90, 10, 70, 10)
    up = await _line(adapter, 40, 20, 40, 30)

    forward = await adapter.sketch_extend(short, [89, 10])
    backward = await adapter.sketch_extend(up, [40, 21])

    assert _lengths(joined) == {a: 60.0, b: 40.0}
    assert _lengths(forward)[short] == 30.0 and wall in _lengths(forward)
    assert _lengths(backward)[up] == 30.0  # down to the line at y = 0


@pytest.mark.asyncio
async def test_convert_and_refusals() -> None:
    adapter = await _sketch()
    face = await adapter.sketch_convert_entities(face_point_mm=[30, 20, 0])
    twice = await adapter.sketch_convert_entities(face_point_mm=[30, 20, 0])
    edges = await adapter.sketch_convert_entities(edge_points_mm=[[100, 100, 0]])
    line = face.data["added"][0]
    p1 = await _line(adapter, 0, 300, 10, 300)
    p2 = await _line(adapter, 0, 310, 10, 310)
    stray = await _line(adapter, 200, 200, 210, 200)

    errors = [
        await adapter.sketch_trim("Nope", [0, 0]),
        await adapter.sketch_trim(line, [0, 0], other="x"),
        await adapter.sketch_trim(line, [5]),
        await adapter.sketch_extend(line, [5]),
        await adapter.sketch_extend("Nope", [0, 0]),
        await adapter.sketch_convert_entities(),
        await adapter.sketch_trim(p1, [5, 305], "corner", p2),
        await adapter.sketch_extend(stray, [209, 200]),
    ]

    assert len(face.data["added"]) == 4 and face.data["converted"] == "face"
    assert "every edge is already there" in (twice.error or "")
    assert edges.data["converted"] == "edge"
    assert _lengths(edges)[edges.data["added"][0]] == 10.0
    assert "No sketch entity 'Nope'" in (errors[0].error or "")
    assert "other goes with mode 'corner' only" in (errors[1].error or "")
    assert "point_mm must be a sketch point" in (errors[2].error or "")
    assert "point_mm must be a sketch point" in (errors[3].error or "")
    assert "No sketch entity 'Nope'" in (errors[4].error or "")
    assert "not both" in (errors[5].error or "")
    assert "The trim changed nothing" in (errors[6].error or "")  # parallel lines
    assert "The extend changed nothing" in (errors[7].error or "")


@pytest.mark.asyncio
async def test_edits_need_a_sketch() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    results = [
        await adapter.sketch_trim("Line1", [0, 0]),
        await adapter.sketch_extend("Line1", [0, 0]),
        await adapter.sketch_convert_entities(face_point_mm=[0, 0, 0]),
    ]

    assert all("No active sketch" in (r.error or "") for r in results)


@pytest.mark.asyncio
async def test_fillet_chamfer_and_split() -> None:
    adapter = await _sketch()
    right = await _line(adapter, 60, 0, 60, 40)
    top = await _line(adapter, 60, 40, 0, 40)
    left = await _line(adapter, 0, 40, 0, 0)

    fillet = await adapter.sketch_fillet(right, top, 10)
    chamfer = await adapter.sketch_chamfer(left, top, 20, distance2_mm=10)
    angled_part = await _sketch()
    a = await _line(angled_part, 0, 0, 50, 0)
    b = await _line(angled_part, 50, 0, 50, 30)
    angled = await angled_part.sketch_chamfer(a, b, 10)
    split = await adapter.sketch_split(right, [60, 10])

    arc = fillet.data["added"][0]
    assert arc.startswith("Arc_e") and fillet.data["radius_mm"] == 10.0
    assert _lengths(fillet)[right] == 30.0 and _lengths(fillet)[top] == 50.0
    assert _lengths(fillet)[arc] == pytest.approx(15.708, abs=1e-3)
    assert _lengths(chamfer)[left] == 20.0 and _lengths(chamfer)[top] == 40.0
    assert _lengths(chamfer)[chamfer.data["added"][0]] == pytest.approx(
        22.3607, abs=1e-3
    )
    assert angled.data["angle_deg"] == 45.0
    assert _lengths(angled)[a] == 40.0 and _lengths(angled)[b] == 20.0
    assert _lengths(split)[right] == 10.0 and len(split.data["added"]) == 1


@pytest.mark.asyncio
async def test_corner_refusals() -> None:
    adapter = await _sketch()
    a = await _line(adapter, 0, 0, 10, 0)
    b = await _line(adapter, 10, 0, 10, 10)
    apart = await _line(adapter, 50, 50, 60, 50)

    errors = [
        await adapter.sketch_fillet(a, b, -1),
        await adapter.sketch_fillet(a, "Nope", 1),
        await adapter.sketch_fillet(a, apart, 1),
        await adapter.sketch_fillet(a, b, 20),
        await adapter.sketch_chamfer(a, b, 5, 30, 2),
        await adapter.sketch_chamfer(a, "Nope", 5),
        await adapter.sketch_chamfer(a, apart, 5),
        await adapter.sketch_split(a, [5]),
        await adapter.sketch_split("Nope", [5, 0]),
        await adapter.sketch_split(a, [5, 3]),
        await adapter.sketch_split(a, [10, 0]),
    ]

    assert "radius_mm must be a positive number" in (errors[0].error or "")
    assert "No sketch entity 'Nope'" in (errors[1].error or "")
    assert "The fillet changed nothing" in (errors[2].error or "")
    assert "The fillet changed nothing" in (errors[3].error or "")  # too big
    assert "not both" in (errors[4].error or "")
    assert "No sketch entity 'Nope'" in (errors[5].error or "")
    assert "The chamfer changed nothing" in (errors[6].error or "")
    assert "point_mm must be a sketch point" in (errors[7].error or "")
    assert "No sketch entity 'Nope'" in (errors[8].error or "")
    assert "The split changed nothing" in (errors[9].error or "")  # off the line
    assert "The split changed nothing" in (errors[10].error or "")  # at its end
