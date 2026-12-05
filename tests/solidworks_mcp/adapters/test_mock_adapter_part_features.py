"""Mock-adapter parity for shell, draft and rib (add-part-features)."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _block() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    await adapter.create_sketch("Front")
    await adapter.add_rectangle(0, 0, 10, 10)
    await adapter.exit_sketch()
    await adapter.create_extrusion(ExtrusionParameters(depth=10))
    return adapter


@pytest.mark.asyncio
async def test_mock_shell() -> None:
    adapter = await _block()

    open_top = await adapter.add_shell(["mock:0"], 1)
    closed = await adapter.add_shell([], 1)
    outward = await adapter.add_shell(["mock:0"], 1, outward=True)
    thick = await adapter.add_shell([], 5)
    off = await adapter.add_shell([[50.0, 50.0, 50.0]], 1)
    bad = await adapter.add_shell([], -1)

    assert open_top.data["name"] == "Shell1"
    assert open_top.data["change"]["volume_after_mm3"] == 1000 - 8 * 8 * 9
    assert closed.data["change"]["volume_after_mm3"] == 1000 - 8**3
    assert outward.data["change"]["volume_after_mm3"] == 12 * 12 * 11 - 1000
    assert "leaves no hollow" in (thick.error or "")
    assert "not a face of the active part" in (off.error or "")
    assert "positive number" in (bad.error or "")


@pytest.mark.asyncio
async def test_mock_draft() -> None:
    adapter = await _block()

    widened = await adapter.add_draft(["mock:2", "mock:3"], "mock:5", 5)
    narrowed = await adapter.add_draft(["mock:2"], "Front Plane", 5, reverse=True)
    same = await adapter.add_draft(["mock:2"], "mock:2", 5)
    plane = await adapter.add_draft(["mock:2"], "Side Plane", 5)
    off = await adapter.add_draft([[50.0, 50.0, 50.0]], "Top Plane", 5)
    off_neutral = await adapter.add_draft(["mock:2"], [50.0, 50.0, 50.0], 5)
    bad = await adapter.add_draft(["mock:2"], "Top Plane", 0)

    assert widened.data["material"] == "added" and widened.data["faces_drafted"] == 2
    assert narrowed.data["material"] == "removed"
    assert narrowed.data["name"] == "Draft2"
    assert "cannot also be a face to draft" in (same.error or "")
    assert "No reference plane named 'Side Plane'" in (plane.error or "")
    assert "not a face of the active part" in (off.error or "")
    assert "not a face of the active part" in (off_neutral.error or "")
    assert "positive number" in (bad.error or "")


@pytest.mark.asyncio
async def test_mock_rib_and_documents() -> None:
    empty = MockSolidWorksAdapter({})
    await empty.connect()
    await empty.create_part()
    none = await empty.add_rib(3)
    adapter = await _block()

    rib = await adapter.add_rib(3, direction="Normal")
    missing = await adapter.add_rib(3, sketch="Sketch9")
    bad = await adapter.add_rib(3, direction="up")
    no_doc = MockSolidWorksAdapter({})
    await no_doc.connect()

    assert "There is no sketch for the rib" in (none.error or "")
    assert rib.data["name"] == "Rib1" and rib.data["direction"] == "normal"
    assert rib.data["change"]["volume_delta_mm3"] == 150.0
    assert "No sketch 'Sketch9' for the rib" in (missing.error or "")
    assert "'parallel' or 'normal'" in (bad.error or "")
    for call in (
        no_doc.add_shell([], 1),
        no_doc.add_draft(["mock:0"], "Top Plane", 5),
        no_doc.add_rib(3),
    ):
        assert not (await call).is_success


@pytest.mark.asyncio
async def test_mock_pattern_linear() -> None:
    adapter = await _block()
    seed = (await adapter.add_shell([], 1)).data["name"]
    await adapter.create_axis("x")

    row = await adapter.pattern_linear([seed], "Right Plane", 4, 2)
    grid = await adapter.pattern_linear(
        [seed], [10.0, 0.0, 0.0], 3, 2, False, "Axis1", 2, 3
    )
    gone = await adapter.pattern_linear(["Nope"], "Right Plane", 2, 2)
    plane = await adapter.pattern_linear([seed], "Side Plane", 2, 2)
    bad = await adapter.pattern_linear([seed], "Right Plane", 1, 2)

    assert row.data["name"] == "LPattern1" and row.data["instances"] == 4
    assert row.data["change"]["volume_delta_mm3"] == -30.0
    assert grid.data["instances"] == 6 and grid.data["count2"] == 2
    assert "No feature named 'Nope' to pattern" in (gone.error or "")
    assert "No reference axis or plane named 'Side Plane'" in (plane.error or "")
    assert "count must be" in (bad.error or "")
    no_doc = MockSolidWorksAdapter({})
    await no_doc.connect()
    assert not (await no_doc.pattern_linear([seed], "Right Plane", 2, 2)).is_success


async def _block_with_hole() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    await adapter.create_sketch("Front")
    await adapter.add_rectangle(0, 0, 10, 10)
    await adapter.add_circle(5, 5, 2)
    await adapter.exit_sketch()
    await adapter.create_extrusion(ExtrusionParameters(depth=10))
    return adapter


@pytest.mark.asyncio
async def test_mock_holes() -> None:
    adapter = await _block()

    two = await adapter.add_hole(
        [[10.0, 5.0, 5.0], [10.0, 2.0, 2.0]], "simple", None, 2
    )
    tapped = await adapter.add_hole(
        [[5.0, 10.0, 5.0]], "tapped", "M3", None, "blind", 6
    )
    spread = await adapter.add_hole(
        [[10.0, 5.0, 5.0], [5.0, 10.0, 5.0]], "simple", None, 2
    )
    off = await adapter.add_hole([[50.0, 5.0, 5.0]], "simple", None, 2)
    bad = await adapter.add_hole([[10.0, 5.0, 5.0]], "simple", "M6", None)

    assert two.data["count"] == 2 and two.data["name"] == "Hole1"
    assert two.data["change"]["volume_delta_mm3"] == pytest.approx(
        -2 * 3.14159265 * 10, rel=1e-6
    )
    assert tapped.data["read_back"]["cosmetic_thread"] is True
    assert tapped.data["asked"]["thread_depth_mm"] == 5.0
    assert "must all lie on one planar face" in (spread.error or "")
    assert "Hole centre" in (off.error or "")
    assert "takes diameter_mm, not size" in (bad.error or "")


@pytest.mark.asyncio
async def test_mock_cosmetic_thread() -> None:
    adapter = await _block_with_hole()
    plain = await _block()

    done = await adapter.add_cosmetic_thread([7.0, 5.0, 10.0], "M4", 5)
    off_rim = await adapter.add_cosmetic_thread([8.0, 5.0, 10.0], "M4", 5)
    no_hole = await plain.add_cosmetic_thread([7.0, 5.0, 10.0], "M4", 5)
    bad = await adapter.add_cosmetic_thread([7.0, 5.0], "M4", 5)
    no_doc = MockSolidWorksAdapter({})
    await no_doc.connect()

    assert done.data["name"] == "Cosmetic Thread1" and done.data["callout"] == "M4"
    assert done.data["change"]["volume_delta_mm3"] == 0.0
    assert "not circular" in (off_rim.error or "") and "not circular" in (
        no_hole.error or ""
    )
    assert "edge must be an [x, y, z] point" in (bad.error or "")
    assert not (await no_doc.add_cosmetic_thread([7.0, 5.0, 10.0], "M4", 5)).is_success
    assert not (await no_doc.add_hole([[0.0, 0.0, 0.0]], "simple", None, 2)).is_success


async def _two_bodies() -> MockSolidWorksAdapter:
    adapter = await _block()
    await adapter.create_sketch("Front")
    await adapter.add_rectangle(5, 0, 15, 10)
    await adapter.exit_sketch()
    await adapter.create_extrusion(ExtrusionParameters(depth=10, merge_result=False))
    return adapter


@pytest.mark.asyncio
async def test_mock_combine_and_split() -> None:
    adapter = await _two_bodies()
    one = await _block()

    add = await adapter.combine_bodies("add", [[0.0, 5.0, 5.0], [10.0, 5.0, 5.0]])
    split = await adapter.split_body("Right Plane")
    sub = await adapter.combine_bodies("subtract", [[10.0, 5.0, 5.0]], [0.0, 5.0, 5.0])
    lonely = await one.combine_bodies("add", [[0.0, 5.0, 5.0], [10.0, 5.0, 5.0]])
    off = await adapter.combine_bodies("add", [[50.0, 5.0, 5.0], [10.0, 5.0, 5.0]])
    plane = await adapter.split_body("Side Plane")
    bad = await adapter.split_body("")
    bad_op = await adapter.combine_bodies("join", [], None)

    assert add.data["change"]["body_count_before"] == 2
    assert add.data["change"]["body_count_after"] == 1
    assert (
        split.data["change"]["body_count_after"] == 2 and split.data["name"] == "Split1"
    )
    assert (
        sub.data["main_body"] == "Body0" and sub.data["change"]["body_count_after"] == 1
    )
    assert "has 1 solid body(ies); add needs 2" in (lonely.error or "")
    assert "Body point" in (off.error or "")
    assert "No reference plane named 'Side Plane'" in (plane.error or "")
    assert "plane must be" in (bad.error or "")
    assert "operation must be one of" in (bad_op.error or "")
    bare = MockSolidWorksAdapter({})
    await bare.connect()
    assert not (await bare.combine_bodies("add", [[0.0, 0, 0], [1.0, 0, 0]])).is_success
    assert not (await bare.split_body("Right Plane")).is_success
    await bare.create_part()
    empty = await bare.split_body("Right Plane")
    assert "does not cut any solid body" in (empty.error or "")
