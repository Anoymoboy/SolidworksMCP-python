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


@pytest.mark.asyncio
async def test_trim_cap_and_gusset_add_features_and_bodies() -> None:
    adapter = await _adapter_with_frame()
    await adapter.add_structural_member(
        "3DSketch1", *_SQUARE, [{"segments": ["Line1", "Line2"]}]
    )
    trim = await adapter.trim_extend_members(
        "end_butt1", [[200, 25, 0]], [[25, 150, 0]], gap_mm=2
    )
    assert trim.data["feature"] == "Trim/Extend1"
    assert trim.data["body_count"] == 2
    assert [m["length_mm"] for m in trim.data["members"]] == [500.0, 300.0]
    cap = await adapter.add_end_cap([500, 0, 20], 5, offset_mm=3)
    assert (cap.data["feature"], cap.data["body_count"]) == ("End cap1", 3)
    gusset = await adapter.add_gusset([[100, 25, 0], [25, 100, 0]], 50, 50, 5)
    assert (gusset.data["feature"], gusset.data["body_count"]) == ("Gusset1", 4)
    again = await adapter.add_end_cap([0, 300, 20], 5)
    assert again.data["feature"] == "End cap2"


@pytest.mark.asyncio
async def test_trim_cap_and_gusset_errors() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert "needs an active part" in (await adapter.add_end_cap([0, 0, 0], 5)).error
    await adapter.create_part()
    assert (
        "is not a weldment"
        in (
            await adapter.trim_extend_members("end_trim", [[0, 0, 0]], [[1, 1, 1]])
        ).error
    )
    assert (
        "is not a weldment"
        in (await adapter.add_gusset([[0, 0, 0], [1, 1, 1]], 50, 50, 5)).error
    )
    assert (
        "ignores a gap"
        in (
            await adapter.trim_extend_members(
                "end_trim", [[0, 0, 0]], [[1, 1, 1]], gap_mm=1
            )
        ).error
    )
    assert (
        "'outward' or 'inward'"
        in (await adapter.add_end_cap([0, 0, 0], 5, direction="up")).error
    )


@pytest.mark.asyncio
async def test_a_member_is_read_and_edited() -> None:
    adapter = await _adapter_with_frame()
    built = await adapter.add_structural_member(
        "3DSketch1",
        *_SQUARE,
        [
            {"segments": ["Line1", "Line2"], "gap_within_group_mm": 2},
            {"segments": ["Line5"], "corner_treatment": "none"},
        ],
    )
    name = built.data["feature"]
    read = await adapter.get_structural_member(name)
    assert read.data["groups"][0]["gap_within_group_mm"] == 2.0
    assert read.data["groups"][1]["corner_treatment"] == "none"

    bigger = await adapter.edit_structural_member(
        name, size="3 x 3 x 0.25", groups=[{"group": 2, "rotation_deg": 45}]
    )
    assert bigger.data["feature"] == "square tube 3 x 3 x 0.25(1)"
    assert bigger.data["renamed_from"] == name
    assert bigger.data["groups"][1]["rotation_deg"] == 45
    assert {m["description"] for m in bigger.data["members"]} == {
        "SQUARE TUBE 3 x 3 x 0.25"
    }

    groups_only = await adapter.edit_structural_member(
        bigger.data["feature"], groups=[{"group": 1, "corner_treatment": "none"}]
    )
    assert groups_only.data["renamed_from"] is None
    assert groups_only.data["size"] == "3 x 3 x 0.25"

    switched = await adapter.edit_structural_member(
        groups_only.data["feature"],
        standard="iso",
        profile_type="angle iron",
        size="30 x 30 x 3",
    )
    assert switched.data["feature"] == "angle iron 30 x 30 x 3(1)"


@pytest.mark.asyncio
async def test_member_read_and_edit_errors() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert "needs an active part" in (await adapter.get_structural_member("x")).error
    assert (
        "needs an active part"
        in (await adapter.edit_structural_member("x", size="1")).error
    )
    adapter = await _adapter_with_frame()
    built = await adapter.add_structural_member(
        "3DSketch1", *_SQUARE, [{"segments": ["Line1"]}]
    )
    name = built.data["feature"]
    assert "No feature named 'x'" in (await adapter.get_structural_member("x")).error
    assert (
        "No feature named 'x'"
        in (await adapter.edit_structural_member("x", size="1")).error
    )
    assert "Nothing to change" in (await adapter.edit_structural_member(name)).error
    assert (
        "the member has 1 group(s)"
        in (
            await adapter.edit_structural_member(
                name, groups=[{"group": 2, "rotation_deg": 1}]
            )
        ).error
    )
    assert (
        "is not a size of 'square tube'"
        in (await adapter.edit_structural_member(name, size="9")).error
    )


async def _profile_sketch(adapter: MockSolidWorksAdapter) -> str:
    await adapter.create_part()
    sketch = await adapter.create_sketch("Front")
    await adapter.add_rectangle(-20, -10, 20, 10)
    await adapter.exit_sketch()
    return sketch.data["name"]


@pytest.mark.asyncio
async def test_a_saved_profile_builds_members() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    name = await _profile_sketch(adapter)
    saved = await adapter.create_weldment_profile(
        name, "mcp", "flat tube", "40 x 20 x 3"
    )
    assert saved.data["description"] == "FLAT TUBE 40 X 20 X 3"
    assert saved.data["profile_document_closed"] is True
    listed = await adapter.list_weldment_profiles("mcp")
    assert listed.data["standards"][0]["types"][0]["sizes"] == ["40 x 20 x 3"]

    await adapter.create_part()
    await adapter.create_3d_sketch()
    await adapter.add_3d_line([0, 0, 0], [300, 0, 0])
    await adapter.exit_sketch()
    member = await adapter.add_structural_member(
        "3DSketch1", "mcp", "flat tube", "40 x 20 x 3", [{"segments": ["Line1"]}]
    )
    assert member.data["members"][0]["length_mm"] == 300.0
    edited = await adapter.edit_structural_member(
        member.data["feature"],
        standard="ansi inch",
        profile_type="pipe",
        size="1.0 sch 40",
    )
    assert edited.data["profile_type"] == "pipe"


@pytest.mark.asyncio
async def test_profile_save_errors() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert (
        "needs an active part"
        in (await adapter.create_weldment_profile("Sketch1", "mcp", "t", "s")).error
    )
    name = await _profile_sketch(adapter)
    assert (
        "may not contain"
        in (await adapter.create_weldment_profile(name, "a/b", "t", "s")).error
    )
    assert (
        "not found as a 2D sketch"
        in (await adapter.create_weldment_profile("Sketch9", "mcp", "t", "s")).error
    )
    assert (
        "already holds profile type"
        in (
            await adapter.create_weldment_profile(name, "ansi inch", "square tube", "9")
        ).error
    )
    assert (await adapter.create_weldment_profile(name, "mcp", "t", "s")).is_success
    name = await _profile_sketch(adapter)
    assert (
        "already exists"
        in (await adapter.create_weldment_profile(name, "mcp", "t", "s")).error
    )
    assert (
        await adapter.create_weldment_profile(name, "mcp", "t", "s", overwrite=True)
    ).is_success
    await adapter.create_sketch("Front")
    assert (
        "still open"
        in (await adapter.create_weldment_profile(name, "mcp", "t", "s2")).error
    )


async def _mock_frame(adapter: MockSolidWorksAdapter) -> None:
    await adapter.create_part()
    await adapter.create_3d_sketch()
    for start, end in (
        ([0, 0, 0], [500, 0, 0]),
        ([500, 0, 0], [500, 300, 0]),
        ([500, 300, 0], [0, 300, 0]),
        ([0, 300, 0], [0, 0, 0]),
    ):
        await adapter.add_3d_line(start, end)
    await adapter.exit_sketch()
    await adapter.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line1", "Line2", "Line3", "Line4"]}],
    )


@pytest.mark.asyncio
async def test_mock_cut_list_folders_are_managed_and_tabled() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await _mock_frame(adapter)
    listed = await adapter.manage_cut_list()
    names = [f["name"] for f in listed.data["folders"]]
    assert len(names) == 2 and listed.data["folder"] is None
    changed = await adapter.manage_cut_list(
        names[0].lower(),
        rename_to="Long rails",
        properties={"FINISH": "PAINT BLACK"},
        exclude=True,
        automatic=False,
        automatic_update=False,
    )
    data = changed.data
    assert data["automatic"] is False and data["automatic_update"] is False
    assert data["folder"]["name"] == "Long rails"
    assert data["folder"]["properties"]["FINISH"] == "PAINT BLACK"
    assert data["folders"][0]["excluded"] is True
    cut = await adapter.get_cut_list_properties()
    assert cut.data["cut_lists"][0]["name"] == "Long rails"
    same = await adapter.manage_cut_list("Long rails", rename_to="Long rails")
    assert same.data["changes"] == []
    back = await adapter.manage_cut_list("Long rails", exclude=False)
    assert back.data["changes"] == ["included 'Long rails'"]
    await adapter.manage_cut_list("Long rails", exclude=True)

    await adapter.create_drawing()
    await adapter.create_drawing_view({"model_path": "C:/frame.sldprt"})
    table = await adapter.insert_weldment_cut_list("Drawing View1")
    assert table.data["row_count"] == 1
    assert table.data["rows"] == [["1", "2", "SQUARE TUBE 2 x 2 x 0.25", "300"]]
    assert table.data["template"] == "cut list.sldwldtbt"


@pytest.mark.asyncio
async def test_mock_cut_list_errors() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_drawing()
    assert "needs an active part" in (await adapter.manage_cut_list()).error
    assert (
        "No view named"
        in (await adapter.insert_weldment_cut_list("Drawing View1")).error
    )
    await adapter.create_drawing_view({"model_path": "C:/frame.sldprt"})
    assert (
        "must show a weldment part"
        in (await adapter.insert_weldment_cut_list("Drawing View1")).error
    )
    assert (
        "must be a .sldwldtbt"
        in (
            await adapter.insert_weldment_cut_list("Drawing View1", "t.sldbomtbt")
        ).error
    )
    await adapter.create_part()
    assert (
        "needs an active drawing"
        in (await adapter.insert_weldment_cut_list("Drawing View1")).error
    )
    assert "has no cut list" in (await adapter.manage_cut_list()).error
    assert "need the folder" in (await adapter.manage_cut_list(exclude=True)).error
    await _mock_frame(adapter)
    names = [f["name"] for f in (await adapter.manage_cut_list()).data["folders"]]
    assert (
        "already exists"
        in (await adapter.manage_cut_list(names[0], rename_to=names[1].upper())).error
    )
    assert (
        "No cut list folder named"
        in (await adapter.manage_cut_list("nope", exclude=True)).error
    )
