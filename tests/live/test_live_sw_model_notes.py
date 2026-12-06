r"""Notes on the 3D model (add-model-notes), on real SolidWorks.

A 60 x 40 x 10 mm plate. The tools go through MCP as an agent would call
them:

- "MACHINE THIS FACE" at (80, 50, 10) with a leader to the top face (model
  point 30, 20, 10): it reads back attached to a face, one leader;
- "PART NO. 1042" at (-20, 0, 0), free;
- the model lists both; deleting the free one leaves one; an unknown name
  is refused; a face point off the part is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_model_notes.py::test_notes_on_the_plate

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_appearance import _tools
from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call


@pytest.mark.asyncio
async def test_notes_on_the_plate(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success

    pointed = await _call(
        tools["add_model_note"],
        {
            "text": "MACHINE THIS FACE",
            "position_mm": [80, 50, 10],
            "face_point_mm": [30, 20, 10],
        },
        "note with a leader to the top face",
    )
    free = await _call(
        tools["add_model_note"],
        {"text": "PART NO. 1042", "position_mm": [-20, 0, 0]},
        "free note",
    )
    off = await _call(
        tools["add_model_note"],
        {"text": "X", "position_mm": [0, 0, 0], "face_point_mm": [200, 200, 200]},
        "a face point off the part",
    )
    listed = await _call(tools["list_model_annotations"], None, "model annotations")
    gone = await _call(
        tools["delete_model_annotation"],
        {"name": free["data"]["name"]},
        "delete the free note",
    )
    unknown = await _call(
        tools["delete_model_annotation"], {"name": "Nope9"}, "delete an unknown note"
    )

    assert pointed["status"] == "success", pointed
    assert (
        pointed["data"]["attached_to"] == ["face"] and pointed["data"]["leaders"] == 1
    )
    assert pointed["data"]["position_mm"][:2] == pytest.approx([80.0, 50.0])
    assert free["data"]["attached_to"] == [] and free["data"]["leaders"] == 0
    assert free["data"]["position_mm"] == pytest.approx([-20.0, 0.0, 0.0])
    assert off["status"] == "error" and off["error_type"] == "invalid_input"
    assert sorted(a["text"] for a in listed["data"]["annotations"]) == [
        "MACHINE THIS FACE",
        "PART NO. 1042",
    ]
    assert gone["data"]["count"] == 1
    assert gone["data"]["annotations"][0]["text"] == "MACHINE THIS FACE"
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
