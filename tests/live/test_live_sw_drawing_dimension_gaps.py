"""Check a drawing move, a feature import and the far side of a 10 mm hole."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from tests.live.test_live_sw_drawing_dimensions import _tools
from tests.live.test_live_sw_drawing_views import _call
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_drawing_dimension_gaps(scratch, tmp_path):
    adapter = scratch.adapter
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    bottom = await adapter.add_line(0, 0, 60, 0)
    left = await adapter.add_line(0, 40, 0, 0)
    assert bottom.is_success and left.is_success
    assert (await adapter.add_line(60, 0, 60, 40)).is_success
    assert (await adapter.add_line(60, 40, 0, 40)).is_success
    for edge, length in ((bottom, 60.0), (left, 40.0)):
        dim = await adapter.add_sketch_dimension(edge.data, None, "linear", length)
        assert dim.is_success, dim.error
    assert (await adapter.exit_sketch()).is_success
    features = await adapter.list_features()
    (owner,) = [f["name"] for f in features.data if f.get("type") == "ProfileFeature"]
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.create_sketch("Front")).is_success
    hole = await adapter.add_circle(30, 20, 5)
    assert hole.is_success
    assert (
        await adapter.add_sketch_dimension(hole.data, None, "diameter", 10.0)
    ).is_success
    assert (await adapter.exit_sketch()).is_success
    cut = await adapter.create_cut_extrude(
        ExtrusionParameters(depth=10, end_condition="ThroughAllBoth")
    )
    assert cut.is_success, cut.error
    path = str(tmp_path / "dimension_plate.SLDPRT")
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    assert (await adapter.create_drawing()).is_success
    placed = await adapter.create_drawing_view(
        {
            "model_path": path,
            "orientation": "front",
            "position_x": 120,
            "position_y": 160,
        }
    )
    assert placed.is_success, placed.error
    view = placed.data["name"]
    assert (await adapter.set_sheet_scale(1, 1)).is_success
    tools = await _tools(adapter)
    far = await _call(
        tools["add_dimension"],
        {
            "view": view,
            "kind": "horizontal",
            "points_mm": [[0, 20, 10], [35, 20, 10]],
            "arc_condition": "max",
        },
        "Left edge to far side",
    )
    assert far["status"] == "success", far
    assert "max" in far["data"]["arc_condition"]
    assert far["data"]["value"] == pytest.approx(30 + 5, abs=0.01)
    name = far["data"]["name"].split("@")[0]
    moved = await _call(
        tools["edit_drawing_annotation"],
        {"name": name, "view": view, "x_mm": 110, "y_mm": 200},
        "Move the dimension",
    )
    assert moved["status"] == "success", moved
    assert moved["data"]["old_position_mm"] != moved["data"]["new_position_mm"]
    assert moved["data"]["new_position_mm"] == pytest.approx([110, 200], abs=0.01)
    result = await adapter.insert_model_dimensions(
        view, features=[owner], marked_only=False
    )
    assert result.is_success, result.error
    names = result.data["inserted_names"]
    assert names and all(n.endswith("@" + owner) for n in names), result.data
    listed = await adapter.analyze_drawing_dimensions()
    assert listed.is_success, listed.error
    actual = {d["name"] for d in listed.data["dimensions"] if d["view"] == view}
    assert actual == {far["data"]["name"], *names}
