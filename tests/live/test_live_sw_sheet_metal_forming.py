"""Real-SolidWorks checks for forming tools and their patterns.

The plate: a 150 x 80 mm closed base flange on Top, 2 mm thick, its top face
at y = 0 (x -75..75, z -40..40). The Design Library louver placed with its
centre at (10, 0, 5) forms 6 mm below the plate and adds 213.8094 mm³.

Measured on SW 2025, 2026-11-13 (``spikes/sheet_metal/probe_forming.py``).

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_sheet_metal_features import _body_count, _tools
from tests.live.test_live_sw_weldments import _show

_CENTRE = [10, 0, 5]


async def _plate(adapter: Any, tools: dict[str, Any]) -> None:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Top")
    assert (await adapter.add_rectangle(-75, -40, 75, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await tools["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert base["status"] == "success", base


def _feature_box(adapter: Any, name: str) -> list[float]:
    """The box (mm) round a feature's faces."""
    from solidworks_mcp.adapters.solidworks.sheet_metal import _flag

    def _read() -> list[float]:
        feature = _flag(adapter.currentModel, "FeatureByName").FeatureByName(name)
        lo, hi = [1e9] * 3, [-1e9] * 3
        for face in _flag(feature, "GetFaces").GetFaces() or ():
            box = _flag(face, "GetBox").GetBox()
            lo = [min(lo[i], box[i]) for i in range(3)]
            hi = [max(hi[i], box[i + 3]) for i in range(3)]
        return [round(v * 1000, 2) for v in lo + hi]

    result = adapter._handle_com_operation("feature_box", _read)
    assert result.is_success, result.error
    return result.data


def _added(data: dict[str, Any]) -> float:
    return data["volume_after_mm3"] - data["volume_before_mm3"]


@pytest.mark.asyncio
async def test_a_louver_on_a_plate_still_flattens(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _plate(adapter, tools)

    louver = await tools["insert_forming_tool"](
        {"tool": "louver", "face_point_mm": _CENTRE}
    )
    _show(adapter)
    evidence("insert_forming_tool louver at (10, 0, 5)", louver)
    assert louver["status"] == "success", louver
    data = louver["data"]
    assert data["tool_path"].lower().endswith("louvers\\louver.sldftp")
    assert data["body_count"] == 1
    assert _added(data) == pytest.approx(213.8094, abs=0.01)
    box = _feature_box(adapter, data["features"][0])
    evidence("louver faces box (mm): centred on z = 5, 8 mm deep", box)
    assert (box[2] + box[5]) / 2 == pytest.approx(5, abs=0.2)

    flat = await tools["set_sheet_metal_flat"]({"flat": True})
    _show(adapter)
    evidence("the part still flattens", flat)
    assert flat["status"] == "success", flat
    assert _body_count(adapter) == 1


@pytest.mark.asyncio
async def test_a_row_of_three_louvers_each_way(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _plate(adapter, tools)
    louver = await tools["insert_forming_tool"](
        {"tool": "louver", "face_point_mm": _CENTRE}
    )
    assert louver["status"] == "success", louver
    seed = louver["data"]["features"][0]
    one = _added(louver["data"])
    seed_box = _feature_box(adapter, seed)

    row = await tools["pattern_forming_tool"](
        {"feature_name": seed, "direction": [-1, 0, 0], "spacing_mm": 30, "count": 3}
    )
    _show(adapter)
    evidence("pattern_forming_tool x3 at 30 mm toward -x", row)
    assert row["status"] == "success", row
    assert row["data"]["route"] == "linear_pattern"
    assert row["data"]["body_count"] == 1
    # Two more louvers: three in all.
    assert _added(row["data"]) == pytest.approx(2 * one, rel=0.005)
    copies = _feature_box(adapter, row["data"]["features"][0])
    evidence(
        "copies' box (mm) against the seed's: 30 and 60 mm toward -x",
        {"seed": seed_box, "copies": copies},
    )
    assert copies[0] == pytest.approx(seed_box[0] - 60, abs=0.01)
    assert copies[3] == pytest.approx(seed_box[3] - 30, abs=0.01)


@pytest.mark.asyncio
async def test_forming_tool_refusals(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _plate(adapter, tools)
    unknown = await tools["insert_forming_tool"](
        {"tool": "no such tool", "face_point_mm": _CENTRE}
    )
    not_a_tool = await tools["insert_forming_tool"](
        {"tool": "C:\\parts\\bracket.sldprt", "face_point_mm": _CENTRE}
    )
    off = await tools["insert_forming_tool"](
        {"tool": "louver", "face_point_mm": [500, 0, 0]}
    )
    no_seed = await tools["pattern_forming_tool"](
        {
            "feature_name": "louver9",
            "direction": [1, 0, 0],
            "spacing_mm": 30,
            "count": 3,
        }
    )
    louver = await tools["insert_forming_tool"](
        {"tool": "louver", "face_point_mm": _CENTRE}
    )
    slanted = await tools["pattern_forming_tool"](
        {
            "feature_name": louver["data"]["features"][0],
            "direction": [1, 0, 1],
            "spacing_mm": 30,
            "count": 3,
        }
    )
    results = [not_a_tool, off, no_seed, slanted]
    evidence(
        "unknown tool, a .sldprt, a point off the part, no such feature, "
        "a direction no edge runs along",
        [unknown, *results],
    )
    assert unknown["error_type"] == "not_found", unknown
    for result in results:
        assert result["error_type"] == "invalid_input", result
    assert "louver" in unknown["message"]  # it lists the library's tools
    assert "is not a forming tool" in not_a_tool["message"]
    assert "No straight edge" in slanted["message"]
