"""Real-SolidWorks checks for Unfold / Fold and a flange round a curved edge.

The L channel: a 100 mm leg along x and a 50 mm leg up y (an open profile on
Front), 2 mm thick, R2, K-factor 0.5, 60 mm deep along z: one bend. Flat, it
is 96 + BA + 46 long, BA = (pi / 2)(2 + 0.5 x 2) = 4.712 mm: 146.712 mm.
The bend's outer face is an R4 arc about (96, 4).

The D plate: a 60 x 60 mm plate with an R30 round end (x 60..90), 2 mm thick
under its top face z = 0.

Measured on SW 2025, 2026-11-13 (``spikes/sheet_metal/probe_unfold_fold.py``,
``probe_fold_marks.py``, ``probe_curved_flange.py``).

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_sheet_metal_features import _body_count, _tools
from tests.live.test_live_sw_weldments import _show

_FIXED = [50, 2, 30]  # the long leg's top face
_BEND = [96 + 4 * math.cos(math.radians(45)), 4 - 4 * math.sin(math.radians(45)), 30]
_FLAT_LENGTH = 96 + math.pi / 2 * (2 + 0.5 * 2) + 46


async def _l_channel(adapter: Any, tools: dict[str, Any]) -> None:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert sketch.is_success, sketch.error
    assert (await adapter.add_line(0, 0, 100, 0)).is_success
    assert (await adapter.add_line(100, 0, 100, 50)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await tools["create_base_flange"](
        {
            "sketch_name": sketch.data,
            "thickness_mm": 2,
            "bend_radius_mm": 2,
            "k_factor": 0.5,
            "depth_mm": 60,
        }
    )
    assert base["status"] == "success", base


def _extent(box: list[float]) -> list[float]:
    return [round(box[i + 3] - box[i], 3) for i in range(3)]


@pytest.mark.asyncio
async def test_unfold_cut_across_the_bend_and_fold(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _l_channel(adapter, tools)

    unfold = await tools["add_unfold"](
        {"fixed_face_point_mm": _FIXED, "bend_points_mm": [_BEND]}
    )
    _show(adapter)
    evidence("add_unfold: flat length (mm), expected 96 + 4.712 + 46 = 146.712", unfold)
    assert unfold["status"] == "success", unfold
    assert unfold["data"]["bends"] == ["BaseBend1"]
    flat = _extent(unfold["data"]["body_box_mm"])
    assert flat == [pytest.approx(_FLAT_LENGTH, abs=0.01), 2.0, 60.0]

    # A 25 x 20 mm slot through the flat bend region (x 95..120, z 20..40).
    sketch = await adapter.create_sketch("Top")
    assert (await adapter.add_rectangle(95, -40, 120, -20)).is_success
    assert (await adapter.exit_sketch()).is_success
    cut = await adapter.create_cut_extrude(
        ExtrusionParameters(
            depth=50,
            end_condition="ThroughAll",
            both_directions=True,
            sketch_name=sketch.data,
        )
    )
    assert cut.is_success, cut.error

    fold = await tools["add_fold"]({"fixed_face_point_mm": _FIXED})
    _show(adapter)
    evidence("add_fold: the L again, with the slot", fold)
    assert fold["status"] == "success", fold
    assert _extent(fold["data"]["body_box_mm"]) == [100.0, 50.0, 60.0]
    # The slot took 25 x 20 x 2 = 1000 mm3 and folded with the part.
    removed = unfold["data"]["volume_after_mm3"] - fold["data"]["volume_after_mm3"]
    assert removed == pytest.approx(1000.0, abs=0.01)
    assert _body_count(adapter) == 1
    # list_features lists the newest first.
    order = [
        f["type"]
        for f in reversed((await adapter.list_features()).data)
        if f["type"] in ("UnFold", "ICE", "Fold")
    ]
    evidence("feature order, oldest first", order)
    assert order == ["UnFold", "ICE", "Fold"]


@pytest.mark.asyncio
async def test_unfold_and_fold_refusals(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _l_channel(adapter, tools)
    not_a_bend = await tools["add_unfold"](
        {"fixed_face_point_mm": _FIXED, "bend_points_mm": [_FIXED]}
    )
    nothing = await tools["add_fold"]({"fixed_face_point_mm": _FIXED})
    unknown = await tools["add_fold"](
        {"fixed_face_point_mm": _FIXED, "bend_names": ["EdgeBend9"]}
    )
    evidence(
        "a flat face as a bend, nothing to fold, an unknown bend",
        [not_a_bend, nothing, unknown],
    )
    for result in (not_a_bend, nothing, unknown):
        assert result["error_type"] == "invalid_input", result
    assert "BaseBend1" in unknown["message"]


@pytest.mark.asyncio
async def test_a_curved_edge_is_refused_with_the_reason(scratch):
    """No API route builds a flange along a curved edge (design.md, phase 3)."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert (await adapter.add_line(0, 0, 60, 0)).is_success
    assert (await adapter.add_arc(60, 30, 60, 0, 60, 60)).is_success
    assert (await adapter.add_line(60, 60, 0, 60)).is_success
    assert (await adapter.add_line(0, 60, 0, 0)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await tools["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert base["status"] == "success", base
    refused = await tools["add_edge_flange"](
        {"edge_points_mm": [[90, 30, 0]], "length_mm": 20}
    )
    _show(adapter)
    evidence("add_edge_flange on the R30 round end", refused)
    assert refused["error_type"] == "invalid_input"
    assert "need a straight edge" in refused["message"]
    assert "along a curved edge" in refused["message"]
