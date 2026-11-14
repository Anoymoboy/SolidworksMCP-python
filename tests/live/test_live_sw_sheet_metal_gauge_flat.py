"""Real-SolidWorks checks for a gauge table on an existing part and the flat check.

Gauge 14 of SOLIDWORKS' aluminium metric sample is 2 mm, R2, K 0.5. Applied
to a 3 mm L-bracket (legs 30 and 50 mm outside, R3, K 0.4) it makes the
bracket 2 mm thick and its blank 72 + pi/2 x 3 mm long, as when the part is
made with that gauge.

The flat check: an L-shaped 2 mm plate (100 x 100 with a 60 x 60 notch) with
40 mm flanges on both inner edges of the notch unfolds them onto each other;
SOLIDWORKS flattens it without a warning. A 100 x 60 x 2 plate with one 40 mm
flange does not overlap; its flat runs 96.7124 mm along z.

Measured on SW 2025, 2026-11-14 (``spikes/sheet_metal/probe_gauge_flat.py``).

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
import os

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_sheet_metal import (
    _ALU_GAUGES,
    _all_tools,
    _flat_length,
    _l_bracket,
)
from tests.live.test_live_sw_weldments import _show

needs_table = pytest.mark.skipif(
    not os.path.exists(_ALU_GAUGES),
    reason="SOLIDWORKS' aluminium sample gauge table is not installed",
)


@needs_table
@pytest.mark.asyncio
async def test_gauge_14_on_an_existing_3_mm_bracket(scratch):
    adapter = scratch.adapter
    t = await _all_tools(adapter)
    base = await _l_bracket(adapter, t, thickness_mm=3, bend_radius_mm=3, k_factor=0.4)
    assert base["status"] == "success", base

    applied = await t["apply_gauge_table"](
        {"gauge_table_path": _ALU_GAUGES, "gauge": "Gauge 14", "bend_radius_mm": 2}
    )
    _show(adapter)
    evidence("apply_gauge_table Gauge 14 on the 3 mm bracket", applied)
    assert applied["status"] == "success", applied
    data = applied["data"]
    assert data["route"] == "gauge_table"
    assert (data["thickness_mm"], data["bend_radius_mm"]) == pytest.approx((2, 2))
    assert data["k_factor"] == pytest.approx(0.5)
    assert data["body_count"] == 1
    assert data["parameters"]["gauge"] == "Gauge 14"

    flat = await _flat_length(t)
    evidence("blank length (mm), 72 + pi/2 x 3", flat)
    assert flat == pytest.approx(72 + math.pi / 2 * 3, abs=0.01)


@needs_table
@pytest.mark.asyncio
async def test_a_gauge_or_radius_the_table_lacks_is_refused(scratch):
    adapter = scratch.adapter
    t = await _all_tools(adapter)
    assert (await _l_bracket(adapter, t, thickness_mm=3, bend_radius_mm=3))[
        "status"
    ] == "success"

    unknown = await t["apply_gauge_table"](
        {"gauge_table_path": _ALU_GAUGES, "gauge": "Gauge 99"}
    )
    evidence("apply_gauge_table Gauge 99", unknown)
    assert unknown["status"] == "error"
    assert "it lists Gauge 10, Gauge 12" in unknown["message"]

    radius = await t["apply_gauge_table"](
        {"gauge_table_path": _ALU_GAUGES, "gauge": "Gauge 14", "bend_radius_mm": 7}
    )
    evidence("apply_gauge_table Gauge 14 at R7", radius)
    assert radius["status"] == "error"
    assert "has no 7 mm bend radius" in radius["message"]

    params = (await t["get_sheet_metal_parameters"]())["data"]
    assert (params["thickness_mm"], params["gauge"]) == (pytest.approx(3), None)


@pytest.mark.asyncio
async def test_a_flat_with_overlapping_flanges_is_reported(scratch):
    adapter = scratch.adapter
    t = await _all_tools(adapter)
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Top")
    pts = [(0, 0), (100, 0), (100, 40), (40, 40), (40, 100), (0, 100)]
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        assert (await adapter.add_line(p[0], p[1], q[0], q[1])).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await t["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert base["status"] == "success", base
    for point in ([70, 0, -40], [40, 0, -70]):
        flange = await t["add_edge_flange"](
            {"edge_points_mm": [point], "length_mm": 40}
        )
        assert flange["status"] == "success", flange
    _show(adapter)

    check = await t["check_flat_pattern"]()
    _show(adapter)
    evidence("check_flat_pattern on the notched plate", check)
    assert check["status"] == "success", check
    data = check["data"]
    assert data["overlaps"] is True
    assert data["overlapping_features"] == ["Edge-Flange1", "Edge-Flange2"]
    assert data["flat_extents_mm"] == pytest.approx([100, 2, 100], abs=0.01)
    params = (await t["get_sheet_metal_parameters"]())["data"]
    assert params["flattened"] is False


@pytest.mark.asyncio
async def test_a_plain_flat_does_not_overlap(scratch):
    adapter = scratch.adapter
    t = await _all_tools(adapter)
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Top")
    assert (await adapter.add_rectangle(-50, -30, 50, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await t["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert base["status"] == "success", base
    flange = await t["add_edge_flange"](
        {"edge_points_mm": [[0, 0, -30]], "length_mm": 40}
    )
    assert flange["status"] == "success", flange

    check = await t["check_flat_pattern"]()
    _show(adapter)
    evidence("check_flat_pattern on a plate with one flange", check)
    assert check["status"] == "success", check
    assert check["data"]["overlaps"] is False
    assert check["data"]["overlapping_features"] == []
    assert check["data"]["flat_extents_mm"] == pytest.approx(
        [100, 2, 96.7124], abs=0.01
    )


@pytest.mark.asyncio
async def test_a_part_built_by_the_tools_exports_its_flat_as_dxf(scratch, tmp_path):
    """The flatten topic end to end: the tools' own part, its flat as a DXF."""
    adapter = scratch.adapter
    t = await _all_tools(adapter)
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Top")
    assert (await adapter.add_rectangle(-50, -30, 50, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await t["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert base["status"] == "success", base
    flange = await t["add_edge_flange"](
        {"edge_points_mm": [[0, 0, -30]], "length_mm": 40}
    )
    assert flange["status"] == "success", flange
    target = tmp_path / "flat.dxf"
    scratch.written_files.append(str(target))

    result = await t["export_flat_pattern"]({"file_path": str(target)})
    _show(adapter)
    evidence("export_flat_pattern of the plate with one flange", result)
    assert result["status"] == "success", result
    assert target.exists() and target.stat().st_size > 0
    text = target.read_text(encoding="latin-1")
    assert "ENTITIES" in text
