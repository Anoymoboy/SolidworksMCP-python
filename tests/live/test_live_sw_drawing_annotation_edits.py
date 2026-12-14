r"""Edit and delete drawing annotations; explode a drawing view, on real SolidWorks.

The 60 x 40 x 10 mm plate's 1:1 drawing (``test_live_sw_drawing_views.py``)
gets a note and the plate's 60 mm width. Through the MCP tools:

- the note's text is changed and it moves to (100, 120) mm; the dimension
  gets the suffix " TYP" and moves to (150, 200) mm; each is read back;
- giving a dimension note text is refused, and an unknown name is not found;
- the note is deleted and the dimension stays.

An assembly of two 40 x 30 x 20 mm blocks with a 100 mm explode step along
x is put on a drawing: exploding its front view widens the view's outline
by 100 mm times the view scale, and collapsing it brings it back.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_drawing_annotation_edits.py

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_drawing_dimensions import _tools
from tests.live.test_live_sw_drawing_views import _call, _plate_drawing
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
async def test_edit_and_delete_a_note_and_a_dimension(scratch, tmp_path):
    tools = await _tools(scratch.adapter)
    front = await _plate_drawing(scratch, tmp_path)
    note = await _call(
        tools["add_note"],
        {"text": "BREAK SHARP EDGES", "position_x": 50, "position_y": 50},
        "add_note",
    )
    assert note["status"] == "success", note
    width = await _call(
        tools["add_dimension"],
        {"view": front, "kind": "horizontal", "points_mm": [[0, 20, 10], [60, 20, 10]]},
        "add_dimension width",
    )
    assert width["status"] == "success", width
    listed = await _call(tools["analyze_drawing_annotations"], {}, "annotations")
    by_type = {a["type"]: a for a in listed["data"]["annotations"]}
    note_name = by_type["note"]["name"]
    dim_name = width["data"]["name"].split("@")[0]

    edited = await _call(
        tools["edit_drawing_annotation"],
        {"name": note_name, "text": "DEBURR ALL EDGES", "position_mm": [100, 120]},
        "edit the note: text and position",
    )
    suffixed = await _call(
        tools["edit_drawing_annotation"],
        {"name": dim_name, "view": front, "suffix": " TYP", "position_mm": [150, 200]},
        "edit the dimension: suffix and position",
    )
    wrong = await _call(
        tools["edit_drawing_annotation"],
        {"name": dim_name, "text": "60"},
        "text on a dimension (refused)",
    )
    missing = await _call(
        tools["delete_drawing_annotation"], {"name": "NoSuchNote"}, "unknown name"
    )
    deleted = await _call(
        tools["delete_drawing_annotation"], {"name": note_name}, "delete the note"
    )
    after = await _call(tools["analyze_drawing_annotations"], {}, "annotations after")

    assert edited["status"] == "success", edited
    assert edited["data"]["text"] == "DEBURR ALL EDGES"
    assert edited["data"]["position_mm"] == pytest.approx([100, 120], abs=0.01)
    assert suffixed["status"] == "success", suffixed
    assert suffixed["data"]["dimension_text"]["suffix"] == " TYP"
    assert suffixed["data"]["position_mm"] == pytest.approx([150, 200], abs=0.01)
    assert wrong["status"] == "error" and wrong["error_type"] == "invalid_input"
    assert missing["status"] == "error" and missing["error_type"] == "not_found"
    assert deleted["status"] == "success", deleted
    assert deleted["data"]["deleted"]["name"] == note_name
    names = [a["name"] for a in after["data"]["annotations"]]
    assert note_name not in names and dim_name in names


@pytest.mark.asyncio
async def test_explode_an_assembly_view(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    block = str(tmp_path / "explode_view_block.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.save_file(block)).is_success
    scratch.written_files.append(block)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(block, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.insert_component(block, 0.05, 0.0, 0.0)).is_success
    moving = (await adapter.list_components()).data[-1]
    assert (await adapter.add_explode_step([moving], "x", 100.0)).is_success
    assert (await adapter.set_exploded(False, None)).is_success
    assembly = str(tmp_path / "explode_view.SLDASM")
    assert (await adapter.save_file(assembly)).is_success
    scratch.written_files.append(assembly)
    assert (await adapter.create_drawing()).is_success
    placed = await adapter.create_drawing_view(
        {
            "model_path": assembly,
            "orientation": "front",
            "position_x": 150,
            "position_y": 150,
        }
    )
    assert placed.is_success, placed.error
    view = placed.data["name"]

    exploded = await _call(
        tools["set_drawing_view_exploded"], {"view": view}, "explode the view"
    )
    collapsed = await _call(
        tools["set_drawing_view_exploded"],
        {"view": view, "exploded": False},
        "collapse the view",
    )
    unknown = await _call(
        tools["set_drawing_view_exploded"], {"view": "No Such View"}, "unknown view"
    )

    def width(outline: list[float]) -> float:
        return outline[2] - outline[0]

    assert exploded["status"] == "success", exploded
    data = exploded["data"]
    assert data["exploded"] is True
    grown = width(data["outline_mm"]) - width(data["outline_before_mm"])
    assert grown == pytest.approx(100.0 * data["scale"], abs=0.5)
    assert collapsed["data"]["exploded"] is False
    assert width(collapsed["data"]["outline_mm"]) == pytest.approx(
        width(data["outline_before_mm"]), abs=0.01
    )
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
