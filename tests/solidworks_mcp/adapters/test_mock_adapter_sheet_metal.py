"""Mock-adapter parity for the sheet metal methods (add-sheet-metal-basics)."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _part_with_sketch() -> tuple[MockSolidWorksAdapter, str]:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    sketch = await adapter.create_sketch("Front")
    await adapter.add_rectangle(-30, -20, 30, 20)
    await adapter.exit_sketch()
    return adapter, sketch.data["name"]


@pytest.mark.asyncio
async def test_base_flange_then_parameters() -> None:
    adapter, sketch = await _part_with_sketch()

    base = await adapter.create_base_flange(sketch, 2, 2, 0.4)
    params = await adapter.get_sheet_metal_parameters()

    assert base.data["feature"] == "Base-Flange1"
    assert base.data["profile"] == "closed"
    assert params.data == {
        "thickness_mm": 2.0,
        "bend_radius_mm": 2.0,
        "bend_allowance_type": "k_factor",
        "k_factor": 0.4,
        "bend_allowance_mm": None,
        "bend_deduction_mm": None,
        "bend_table_path": None,
        "gauge_table_path": None,
        "gauge": None,
        "flattened": False,
        "bend_count": 0,
    }


@pytest.mark.asyncio
async def test_bend_calculation_is_kept_and_changed() -> None:
    adapter, sketch = await _part_with_sketch()

    base = await adapter.create_base_flange(
        sketch,
        2,
        2,
        depth_mm=20,
        bend_calculation="bend_deduction",
        bend_deduction_mm=3.5,
    )
    assert base.data["parameters"]["bend_allowance_type"] == "bend_deduction"
    assert base.data["parameters"]["k_factor"] is None
    await adapter.set_sheet_metal_flat(True)

    changed = await adapter.set_sheet_metal_bend_parameters("k_factor", 0.4)

    assert changed.data["bends_changed"] == 1
    assert changed.data["folded_first"] is True
    assert changed.data["parameters"]["k_factor"] == 0.4
    assert changed.data["parameters"]["flattened"] is False
    bad = await adapter.set_sheet_metal_bend_parameters("bend_table")
    assert bad.error == "bend_table needs bend_table_path"


@pytest.mark.asyncio
async def test_gauge_part_and_bend_parameter_guards() -> None:
    adapter, sketch = await _part_with_sketch()
    assert (
        "not sheet metal"
        in (await adapter.set_sheet_metal_bend_parameters("k_factor")).error
    )
    lone_gauge = await adapter.create_base_flange(sketch, gauge="Gauge 14")
    assert "give both or neither" in lone_gauge.error
    gauge = await adapter.create_base_flange(
        sketch, gauge_table_path="t.xlsx", gauge="Gauge 14"
    )
    assert gauge.data["parameters"]["thickness_mm"] is None
    assert gauge.data["parameters"]["k_factor"] == 0.5


@pytest.mark.asyncio
async def test_open_profile_has_a_bend() -> None:
    adapter, sketch = await _part_with_sketch()

    base = await adapter.create_base_flange(sketch, 2, 2, depth_mm=30)

    assert base.data["profile"] == "open"
    assert base.data["parameters"]["bend_count"] == 1


@pytest.mark.asyncio
async def test_base_flange_refusals() -> None:
    adapter, sketch = await _part_with_sketch()

    assert (await adapter.create_base_flange(sketch, 0, 2)).error == (
        "thickness_mm must be greater than 0"
    )
    assert "No sketch named" in (await adapter.create_base_flange("Nope", 2, 2)).error
    await adapter.create_base_flange(sketch, 2, 2)
    second = await adapter.create_base_flange(sketch, 2, 2)
    assert "already has a base flange" in second.error

    empty = MockSolidWorksAdapter({})
    await empty.connect()
    assert "needs an active part" in (await empty.create_base_flange("S", 2, 2)).error


@pytest.mark.asyncio
async def test_flanges_hems_and_flat_state() -> None:
    adapter, sketch = await _part_with_sketch()
    await adapter.create_base_flange(sketch, 2, 2)

    flat = await adapter.set_sheet_metal_flat(True)
    same = await adapter.set_sheet_metal_flat(True)
    flanges = await adapter.add_edge_flange([[0, 20, 0], [0, -20, 0]], 15)
    hem = await adapter.add_hem([[30, 0, 0]], length_mm=6)

    assert flat.data["changed"] is True and same.data["changed"] is False
    assert flanges.data["features"] == ["Edge-Flange1", "Edge-Flange2"]
    assert flanges.data["folded_first"] is True
    assert hem.data["features"] == ["Hem1"]
    assert hem.data["bend_count"] == 3
    assert hem.data["width_route"] == "full_edge"
    offset = await adapter.add_edge_flange([[0, 20, 0]], 15, end_offset_mm=5)
    assert (offset.data["start_offset_mm"], offset.data["end_offset_mm"]) == (0.0, 5)
    mitred = await adapter.add_edge_flange(
        [[0, 20, 0], [0, -20, 0]], 15, one_feature=True, start_offset_mm=1
    )
    assert "apply to separate flanges" in mitred.error
    flange = flanges.data["features"][0]
    edited = await adapter.edit_flange_profile(flange, length_mm=20, relief_type="tear")
    assert edited.data["features"] == [flange] and edited.data["relief_type"] == "tear"
    plain = await adapter.edit_flange_profile(flange, start_offset_mm=2)
    assert plain.data["relief_type"] == "default"
    assert "Nothing to change" in (await adapter.edit_flange_profile(flange)).error
    assert (
        "No edge flange named 'Hem1'"
        in (await adapter.edit_flange_profile("Hem1", length_mm=5)).error
    )
    radius = await adapter.set_bend_radius(flange, 5, "k_factor", 0.4)
    assert radius.data["bend_radius_mm"] == 5.0
    assert radius.data["bend_calculation"] == {"type": "k_factor", "k_factor": 0.4}
    assert radius.data["part_bend_radius_mm"] == 2
    assert (await adapter.set_bend_radius(flange, 5)).data["bend_calculation"] is None
    assert "radius_mm" in (await adapter.set_bend_radius(flange, 0)).error
    assert "No edge flange" in (await adapter.set_bend_radius("X", 5)).error
    await adapter.set_sheet_metal_flat(True)
    gauge = await adapter.apply_gauge_table("alu.xlsx", "Gauge 14", 3)
    assert (gauge.data["gauge"], gauge.data["bend_radius_mm"]) == ("Gauge 14", 3.0)
    assert gauge.data["folded_first"] is True
    assert (await adapter.apply_gauge_table("alu.xlsx", "Gauge 14")).data[
        "bend_radius_mm"
    ] == 3.0
    assert "gauge needs" in (await adapter.apply_gauge_table("alu.xlsx", "")).error
    await adapter.set_sheet_metal_flat(True)
    check = await adapter.check_flat_pattern()
    assert (check.data["overlaps"], check.data["was_flat"], check.data["folded"]) == (
        False,
        True,
        True,
    )
    inset = await adapter.add_hem([[30, 5, 0]], length_mm=6, inset_start_mm=2)
    assert inset.data["width_route"] == "split_line"
    assert (inset.data["inset_start_mm"], inset.data["inset_end_mm"]) == (2.0, 0.0)
    bad = await adapter.add_hem([[30, 5, 0]], length_mm=6, miter_gap_mm=-1)
    assert "miter_gap_mm must be 0 or more" in bad.error
    assert (await adapter.get_sheet_metal_parameters()).data["flattened"] is False


@pytest.mark.asyncio
async def test_one_feature_puts_every_edge_in_one_flange() -> None:
    adapter, sketch = await _part_with_sketch()
    await adapter.create_base_flange(sketch, 2, 2)

    flanges = await adapter.add_edge_flange(
        [[0, 20, 0], [0, -20, 0], [30, 0, 0]], 15, one_feature=True, gap_mm=0.5
    )

    assert flanges.data["features"] == ["Edge-Flange1"]
    assert flanges.data["bend_count"] == 3
    negative = await adapter.add_edge_flange(
        [[0, 20, 0]], 15, one_feature=True, gap_mm=-1
    )
    assert "gap_mm" in negative.error


@pytest.mark.asyncio
async def test_miter_flange_is_one_feature_with_a_bend_per_edge() -> None:
    adapter, sketch = await _part_with_sketch()
    await adapter.create_base_flange(sketch, 2, 2)

    miter = await adapter.add_miter_flange(
        [[25, 0, 0], [1, 1, 0], [0, 50, 0]],
        [[50, 0, 0], [50, 15, 0]],
        gap_mm=0.5,
        trim_side_bends=True,
    )

    assert miter.data["features"] == ["Miter Flange1"]
    assert miter.data["bend_count"] == 3
    flat = await adapter.add_miter_flange([[25, 0, 0]], [[1, 1, 1], [1, 1, 1]])
    assert "must differ" in flat.error


@pytest.mark.asyncio
async def test_closed_corner_adds_a_feature_and_no_bend() -> None:
    adapter, sketch = await _part_with_sketch()
    await adapter.create_base_flange(sketch, 2, 2)
    await adapter.add_edge_flange([[0, 20, 0], [30, 0, 0]], 20)
    await adapter.set_sheet_metal_flat(True)

    corner = await adapter.add_closed_corner([[29, 16, 10]], "overlap", 0.1, 0.5)

    assert corner.data["features"] == ["Closed Corner1"]
    assert corner.data["bend_count"] == 2
    assert corner.data["folded_first"] is True
    assert corner.data["faces"] == 1
    assert corner.data["corner_type"] == "overlap"
    assert corner.data["overlap_ratio"] == 0.5
    assert corner.data["open_bend_region"] is False
    bad = await adapter.add_closed_corner([[0, 0, 0]], "mitre")
    assert "corner_type" in bad.error
    plain, _ = await _part_with_sketch()
    assert "not sheet metal" in (await plain.add_closed_corner([[0, 0, 0]])).error


@pytest.mark.asyncio
async def test_sketched_bend_and_jog_add_one_and_two_bends() -> None:
    adapter, sketch = await _part_with_sketch()
    await adapter.create_base_flange(sketch, 2, 2)
    line = [[0, -20, 0], [0, 20, 0]]

    bend = await adapter.add_sketched_bend([0, 0, 0], line, [-25, 0, 0])
    jog = await adapter.add_jog([0, 0, 0], line, [-25, 0, 0], 10)

    assert bend.data["features"] == ["Sketched Bend1"]
    assert bend.data["bend_count"] == 1
    assert jog.data["features"] == ["Sketched Bend2", "Sketched Bend3"]
    assert jog.data["bend_count"] == 3
    assert jog.data["route"] == "two_sketched_bends"
    bad_angle = await adapter.add_jog([0, 0, 0], line, [-25, 0, 0], 10, angle_deg=120)
    assert "at most 90" in bad_angle.error
    bad_line = await adapter.add_sketched_bend([0, 0, 0], [[0, 0, 0]], [-25, 0, 0])
    assert "line_mm" in bad_line.error
    plain, _ = await _part_with_sketch()
    assert (
        "not sheet metal" in (await plain.add_jog([0, 0, 0], line, [1, 0, 0], 5)).error
    )


@pytest.mark.asyncio
async def test_sheet_metal_errors() -> None:
    adapter, sketch = await _part_with_sketch()

    plain = await adapter.get_sheet_metal_parameters()
    assert "not sheet metal" in plain.error
    assert "not sheet metal" in (await adapter.set_sheet_metal_flat(True)).error

    await adapter.create_base_flange(sketch, 2, 2)
    assert (
        await adapter.add_edge_flange([], 10)
    ).error == "Give at least one edge point"
    assert "length_mm" in (await adapter.add_edge_flange([[0, 0, 0]], 0)).error
    assert "hem_type" in (await adapter.add_hem([[0, 0, 0]], "x")).error

    await adapter.disconnect()
    assert "needs an active part" in (await adapter.add_hem([[0, 0, 0]])).error
    assert (
        "needs an active part"
        in (await adapter.edit_flange_profile("Edge-Flange1", length_mm=5)).error
    )
    assert (
        "needs an active part" in (await adapter.apply_gauge_table("t.xlsx", "G")).error
    )
    assert "needs an active part" in (await adapter.check_flat_pattern()).error


@pytest.mark.asyncio
async def test_unfold_and_fold_name_the_bends() -> None:
    adapter, sketch = await _part_with_sketch()
    await adapter.create_base_flange(sketch, 2, 2)
    assert "no bends to unfold" in (await adapter.add_unfold([0, 0, 0])).error
    await adapter.add_edge_flange([[0, 20, 0], [30, 0, 0]], 20)
    assert "no Unfold to fold back" in (await adapter.add_fold([0, 0, 0])).error

    await adapter.set_sheet_metal_flat(True)
    every = await adapter.add_unfold([0, 0, 0])
    assert every.data["features"] == ["Unfold1"]
    assert (
        every.data["bends"] == ["Bend1", "Bend2"] and every.data["folded_first"] is True
    )
    one = await adapter.add_unfold([0, 0, 0], [[0, 21, 1]])
    assert one.data["bends"] == ["Bend1"]
    fold = await adapter.add_fold([0, 0, 0])
    assert fold.data["features"] == ["Fold1"] and fold.data["bends"] == ["Bend1"]
    named = await adapter.add_fold([0, 0, 0], ["Bend2"])
    assert named.data["bends"] == ["Bend2"]
    assert "'Nope' is not a bend" in (await adapter.add_fold([0, 0, 0], ["Nope"])).error
    assert "fixed_face_point_mm must be" in (await adapter.add_unfold([0, 0])).error
    assert "bend_names needs" in (await adapter.add_fold([0, 0, 0], [])).error
    plain, _ = await _part_with_sketch()
    assert "not sheet metal" in (await plain.add_unfold([0, 0, 0])).error
    assert "not sheet metal" in (await plain.add_fold([0, 0, 0])).error


@pytest.mark.asyncio
async def test_convert_makes_a_solid_part_sheet_metal() -> None:
    adapter, _sketch = await _part_with_sketch()
    edges = [[0, 40, 30], [0, 40, -30]]
    result = await adapter.convert_to_sheet_metal([0, 40, 0], 1.5, 1.5, edges)
    assert result.is_success, result.error
    data = result.data
    assert data["features"] == ["Sheet-Metal1", "Convert-Solid1"]
    assert data["bends"] == ["Bend1", "Bend2"] and data["corner_type"] == "open_butt"
    params = await adapter.get_sheet_metal_parameters()
    assert params.data["thickness_mm"] == 1.5 and params.data["bend_count"] == 2
    again = await adapter.convert_to_sheet_metal([0, 40, 0], 1.5, 1.5, edges)
    assert "already sheet metal" in again.error
    bad = await adapter.convert_to_sheet_metal([0, 40, 0], 0, 1.5, edges)
    assert "thickness_mm must be more than 0" in bad.error
    await adapter.disconnect()
    closed = await adapter.convert_to_sheet_metal([0, 40, 0], 1.5, 1.5, edges)
    assert not closed.is_success


@pytest.mark.asyncio
async def test_forming_tools_place_and_pattern() -> None:
    adapter, sketch = await _part_with_sketch()
    assert (
        "not sheet metal"
        in (await adapter.insert_forming_tool("louver", [0, 0, 0])).error
    )
    assert (
        "not sheet metal"
        in (await adapter.pattern_forming_tool("louver1", [1, 0, 0], 30, 3)).error
    )
    await adapter.create_base_flange(sketch, 2, 2)
    placed = await adapter.insert_forming_tool("C:/tools/louver.sldftp", [0, 0, 0], 90)
    assert placed.data["features"] == ["louver1"]
    assert placed.data["rotation_deg"] == 90.0
    assert (
        "is not a forming tool"
        in (await adapter.insert_forming_tool("bracket.sldprt", [0, 0, 0])).error
    )
    assert (
        "face_point_mm must be"
        in (await adapter.insert_forming_tool("louver", [0, 0])).error
    )
    row = await adapter.pattern_forming_tool("louver1", [1, 0, 0], 30, 3)
    assert row.data["features"] == ["LPattern1"] and row.data["count"] == 3
    assert (
        "features: louver1"
        in (await adapter.pattern_forming_tool("louver9", [1, 0, 0], 30, 3)).error
    )
    await adapter.set_sheet_metal_flat(True)
    again = await adapter.insert_forming_tool("dimple", [0, 0, 0])
    assert again.data["folded_first"] is True
