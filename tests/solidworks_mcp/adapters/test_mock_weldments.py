"""The mock adapter's weldments: 3D sketch lines, profiles, members, cut list."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_FRAME = [
    ([0, 0, 0], [500, 0, 0]),
    ([500, 0, 0], [500, 300, 0]),
    ([500, 300, 0], [0, 300, 0]),
    ([0, 300, 0], [0, 0, 0]),
    ([0, 0, 0], [0, 0, 400]),
]
_SQUARE = ("ansi inch", "square tube", "2 x 2 x 0.25")


async def _adapter_with_frame() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    assert (await adapter.create_3d_sketch()).data == "3DSketch1"
    for start, end in _FRAME:
        assert (await adapter.add_3d_line(start, end)).is_success
    await adapter.exit_sketch()
    return adapter


@pytest.mark.asyncio
async def test_a_frame_and_a_leg_make_three_cut_list_folders() -> None:
    adapter = await _adapter_with_frame()
    result = await adapter.add_structural_member(
        "3DSketch1",
        *_SQUARE,
        [{"segments": ["Line1", "Line2", "Line3", "Line4"]}, {"segments": ["Line5"]}],
    )
    assert result.is_success, result.error
    data = result.data
    assert data["feature"] == "square tube 2 x 2 x 0.25(1)"
    assert data["weldment_added"] is True
    assert data["body_count"] == 5
    assert [(m["quantity"], m["length_mm"]) for m in data["members"]] == [
        (2, 500.0),
        (2, 300.0),
        (1, 400.0),
    ]
    cut = await adapter.get_cut_list_properties()
    assert len(cut.data["cut_lists"]) == 3

    again = await adapter.add_structural_member(
        "3DSketch1", "iso", "square tube", "20 x 20 x 2", [{"segments": ["Line1"]}]
    )
    assert again.data["weldment_added"] is False
    assert again.data["feature"] == "square tube 20 x 20 x 2(2)"


@pytest.mark.asyncio
async def test_lines_and_sketches_are_checked() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert "needs an active part" in (await adapter.create_3d_sketch()).error
    await adapter.create_part()
    missing = await adapter.add_3d_line([0, 0, 0], [1, 0, 0])
    assert "create_3d_sketch first" in missing.error
    assert "same point" in (await adapter.add_3d_line([1, 1, 1], [1, 1, 1])).error
    await adapter.create_sketch("Front")
    assert "already open" in (await adapter.create_3d_sketch()).error
    assert "is 2D" in (await adapter.add_3d_line([0, 0, 0], [1, 0, 0])).error


@pytest.mark.asyncio
async def test_member_errors_name_what_exists() -> None:
    adapter = await _adapter_with_frame()
    one = [{"segments": ["Line1"]}]
    cases = [
        (("3DSketch1", "din", "x", None, one), "it has: ansi inch, iso"),
        (("3DSketch1", *_SQUARE, []), "at least one group"),
        (("Sketch9", *_SQUARE, one), "the mock knows the segments of 3D sketches"),
        (("3DSketch1", *_SQUARE, [{"segments": ["Line9"]}]), "it has: Line1, Line2"),
        (
            ("3DSketch1", *_SQUARE, [{"segments": ["Line1", "Line4", "Line5"]}]),
            "Group 1 branches",
        ),
    ]
    for args, problem in cases:
        result = await adapter.add_structural_member(*args)
        assert problem in result.error
    assert (await adapter.get_cut_list_properties()).is_success is False

    await adapter.create_3d_sketch()
    still_open = await adapter.add_structural_member("3DSketch2", *_SQUARE, one)
    assert "still open" in still_open.error


@pytest.mark.asyncio
async def test_a_member_needs_a_part() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    result = await adapter.add_structural_member("3DSketch1", *_SQUARE, [])
    assert "needs an active part" in result.error


@pytest.mark.asyncio
async def test_the_canned_profile_library() -> None:
    adapter = MockSolidWorksAdapter({})
    listed = await adapter.list_weldment_profiles()
    assert [s["name"] for s in listed.data["standards"]] == ["ansi inch", "iso"]
    sized = await adapter.list_weldment_profiles("iso", "angle iron")
    assert sized.data["standards"][0]["types"][0]["sizes"] == [
        "30 x 30 x 3",
        "50 x 50 x 5",
    ]
    assert (
        "it has: ansi inch, iso" in (await adapter.list_weldment_profiles("din")).error
    )


@pytest.mark.asyncio
async def test_disconnect_forgets_the_weldment() -> None:
    adapter = await _adapter_with_frame()
    await adapter.add_structural_member(
        "3DSketch1", *_SQUARE, [{"segments": ["Line1"]}]
    )
    await adapter.disconnect()
    assert "_weldment_state" not in vars(adapter)
