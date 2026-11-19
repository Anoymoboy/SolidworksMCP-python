"""The mock adapter's weldments: 3D sketch lines, profiles, members, cut list."""

from __future__ import annotations

import math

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
            await adapter.trim_extend_members("end_miter", [[0, 0, 0]], [[1, 1, 1]])
        ).error
    )
    assert (
        "is not a weldment"
        in (await adapter.add_gusset([[0, 0, 0], [1, 1, 1]], 50, 50, 5)).error
    )
    assert (
        "trim_members_to_plane"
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
async def test_mock_pierce_point_is_recorded_and_edited() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await _mock_frame(adapter)
    built = await adapter.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line1"]}],
        "bottom_mid",
    )
    assert built.is_success, built.error
    assert built.data["pierce_point_mm"] is None  # the mock knows no profile size
    read = await adapter.get_structural_member(built.data["feature"])
    assert read.data["pierce_point"] == "bottom_mid"
    edited = await adapter.edit_structural_member(
        built.data["feature"], pierce_point=[0.0, -25.4]
    )
    assert edited.is_success, edited.error
    assert edited.data["pierce_point_mm"] == [0.0, -25.4]
    centred = await adapter.edit_structural_member(
        built.data["feature"], pierce_point="center"
    )
    assert centred.data["pierce_point"] is None
    bad = await adapter.edit_structural_member(built.data["feature"], pierce_point="x")
    assert "pierce_point must be one of" in bad.error


@pytest.mark.asyncio
async def test_mock_unsorted_weldment_gets_folders_from_automatic() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await _mock_frame(adapter)
    state = adapter._wm_mock_cut_list_state(adapter._mock_doc_key())
    state["automatic"], state["sorted"] = False, False
    empty = await adapter.manage_cut_list()
    assert empty.data["folders"] == [] and "automatic: true" in empty.data["note"]
    assert "no cut list" in (await adapter.get_cut_list_properties()).error
    sorted_ = await adapter.manage_cut_list(automatic=True)
    assert len(sorted_.data["folders"]) == 2 and sorted_.data["note"] is None
    kept = await adapter.manage_cut_list(automatic=False)
    assert len(kept.data["folders"]) == 2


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


# ---- weldment-benchmark-gaps: arcs, lengths, plane trims, corners, body mass ------------


async def _mock_benchmark_frame(adapter: MockSolidWorksAdapter) -> None:
    """A 1700 x 1000 base with an R500 end, and one leg (the benchmark's Q2 base)."""
    await adapter.create_part()
    await adapter.create_3d_sketch()
    await adapter.add_3d_line([0, 0, 0], [1700, 0, 0])
    await adapter.add_3d_arc([1700, 0, 0], [2200, 0, -500], [1700, 0, -1000])
    await adapter.add_3d_line([1700, 0, -1000], [0, 0, -1000])
    await adapter.add_3d_line([0, 0, -1000], [0, 0, 0])
    await adapter.add_3d_line([0, 0, 0], [0, 700, 0])
    await adapter.exit_sketch()


@pytest.mark.asyncio
async def test_mock_arcs_lengths_and_alignment() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await _mock_benchmark_frame(adapter)
    lengths = await adapter.get_sketch_lengths("3DSketch1")
    assert [s["name"] for s in lengths.data["segments"]] == [
        "Line1",
        "Arc1",
        "Line2",
        "Line3",
        "Line4",
    ]
    assert lengths.data["total_length_mm"] == pytest.approx(
        1700 + 500 * math.pi + 1700 + 1000 + 700, abs=1e-5
    )
    built = await adapter.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [
            {
                "segments": ["Line1", "Arc1", "Line2", "Line3"],
                "corner_treatment": "butt1",
            },
            {"segments": ["Line4"], "align_with_segment": "Line1"},
        ],
    )
    assert built.is_success, built.error
    assert any(
        m["length_mm"] == pytest.approx(1570.8, abs=0.01) for m in built.data["members"]
    )
    read = await adapter.get_structural_member(built.data["feature"])
    assert read.data["groups"][0]["corner_treatment"] == "butt1"
    assert read.data["groups"][1]["align_axis"] == "horizontal"
    assert read.data["groups"][0]["align_axis"] is None
    edited = await adapter.edit_structural_member(
        built.data["feature"],
        groups=[
            {"group": 1, "align_with_segment": "Line4"},
            {"group": 2, "align_axis": "vertical"},
        ],
    )
    groups = edited.data["groups"]
    assert (groups[0]["align_with_segment"], groups[0]["align_axis"]) == (
        "Line4",
        "horizontal",
    )
    assert groups[1]["align_axis"] == "vertical"
    unknown = await adapter.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line4"], "align_with_segment": "Line9"}],
    )
    assert "'Line9' is not a segment" in unknown.error


@pytest.mark.asyncio
async def test_mock_arc_and_length_errors() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert "needs an active part" in (await adapter.get_sketch_lengths("S")).error
    await adapter.create_part()
    arc = ([0, 0, 0], [10, 10, 0], [20, 0, 0])
    assert (
        "lie on one line"
        in (await adapter.add_3d_arc([0, 0, 0], [1, 1, 1], [2, 2, 2])).error
    )
    assert "call create_3d_sketch first" in (await adapter.add_3d_arc(*arc)).error
    await adapter.create_sketch("Front")
    assert "use add_arc" in (await adapter.add_3d_arc(*arc)).error
    await adapter.exit_sketch()
    assert "not found" in (await adapter.get_sketch_lengths("Sketch1")).error


@pytest.mark.asyncio
async def test_mock_plane_trim_and_corner() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    assert (
        "is not a weldment"
        in (
            await adapter.trim_members_to_plane([[0, 0, 0]], face_point_mm=[0, 45, 0])
        ).error
    )
    await _mock_benchmark_frame(adapter)
    await adapter.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line1", "Arc1", "Line2", "Line3"]}, {"segments": ["Line4"]}],
    )
    by_face = await adapter.trim_members_to_plane(
        [[25, 300, 0]], face_point_mm=[0, 25, -500]
    )
    assert by_face.data["feature"] == "SurfaceCut1" and by_face.data["members_cut"] == 1
    assert by_face.data["kept_side_normal"] is None
    by_normal = await adapter.trim_members_to_plane(
        [[25, 300, 0]], point_mm=[0, 655, 0], normal=[0, -1, 0]
    )
    assert by_normal.data["kept_side_normal"] == [0, -1, 0]
    assert "not both" in (await adapter.trim_members_to_plane([[0, 0, 0]])).error

    corner = await adapter.miter_corner("3DSketch1", ["Line1", "Line3", "Line4"])
    assert corner.is_success, corner.error
    assert corner.data["corner_mm"] == [0, 0, 0]
    assert len(corner.data["features"]) == 3 + 6
    assert "not found" in (await adapter.miter_corner("Nope", ["Line1", "Line3"])).error
    assert (
        "'Line9' is not a segment"
        in (await adapter.miter_corner("3DSketch1", ["Line1", "Line9"])).error
    )
    assert (
        "'Arc1' is not a straight segment"
        in (await adapter.miter_corner("3DSketch1", ["Line1", "Arc1"])).error
    )
    assert (
        "do not all share one end point"
        in (await adapter.miter_corner("3DSketch1", ["Line1", "Line2"])).error
    )
    assert "two or more" in (await adapter.miter_corner("3DSketch1", ["Line1"])).error

    gapped = await adapter.miter_corner("3DSketch1", ["Line1", "Line3"], gap_mm=3.0)
    assert gapped.data["gap_mm"] == 3.0 and gapped.data["squared_off"] == []
    assert (
        "zero or more"
        in (
            await adapter.miter_corner("3DSketch1", ["Line1", "Line3"], gap_mm=-1)
        ).error
    )
    extended = await adapter.trim_members_to_plane(
        [[25, 300, 0]], point_mm=[0, 45, 0], normal=[0, 1, 0], extend=True, gap_mm=4
    )
    assert extended.data["plane_point_mm"] == [0.0, 49.0, 0.0]
    assert extended.data["gap_mm"] == 4 and len(extended.data["extended"]) == 1
    assert (
        "zero or more"
        in (
            await adapter.trim_members_to_plane(
                [[25, 300, 0]], face_point_mm=[0, 25, -500], gap_mm=-1
            )
        ).error
    )


@pytest.mark.asyncio
async def test_mock_body_mass() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert "needs an active part" in (await adapter.get_body_mass_properties()).error
    await adapter.create_part()
    assert "no solid bodies" in (await adapter.get_body_mass_properties()).error
    await _mock_benchmark_frame(adapter)
    await adapter.add_structural_member(
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        [{"segments": ["Line1", "Arc1", "Line2", "Line3"]}, {"segments": ["Line4"]}],
    )
    every = await adapter.get_body_mass_properties()
    assert len(every.data["bodies"]) == 5
    leg = await adapter.get_body_mass_properties([[25, 350, 0]])
    row = leg.data["bodies"][0]
    assert row["volume_mm3"] == pytest.approx(700 * 1000.0)
    assert row["mass_g"] == pytest.approx(700 * 1000.0 * 7.85e-6 * 1000)
    assert row["center_of_mass_mm"] == pytest.approx([0, 350, 0])
    assert (
        "needs x, y and z" in (await adapter.get_body_mass_properties([[1, 2]])).error
    )
    # A zero-length segment's direction does not matter: the end point is the body.
    assert (await adapter.get_body_mass_properties([[1700, 0, 0]])).is_success
