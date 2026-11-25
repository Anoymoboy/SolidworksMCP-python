"""Real-SolidWorks checks for hem width (insets) and the hem mitre gap.

Sheet metal benchmark Q6: Q4's channel (200 long, 110 wide, 40 deep, 1.2 thick, R1, K
0.32, mitre-flanged ends 18 deep, the octagon cut, no holes), two 10 mm open
hems (gap 1) inside on the end frames' middle strips, stopping 2 mm short of
each end ("Edit hem width"); 1060 Alloy. The answer key is 138.13 g; the hems
run 18.354..91.646 mm along y, so inset they run 20.354..89.646.

The mitre gap: closed 6 mm hems on two adjacent top edges of a 100 x 60 x 1.2
plate, one feature; a 1 mm gap adds 1008.31 mm3 against 1018.49 without.

Measured on SW 2025, 2026-11-14 (``spikes/sheet_metal/probe_hem_width.py``).

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_weldments import _show

A, B, C, D = 200, 110, 40, 18


async def _all_tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools import register_tools

    mcp = FastMCP("sheet-metal-hems-live")
    await register_tools(mcp, adapter, {})
    return {tool.name: tool.fn for tool in await mcp.list_tools()}


async def _q6_part(adapter: Any, t: dict[str, Any]) -> None:
    """Q4's channel without holes, built through the tools."""
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    for p, q in (((C, B), (0, B)), ((0, B), (0, 0)), ((0, 0), (C, 0))):
        assert (await adapter.add_line(p[0], p[1], q[0], q[1])).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await t["create_base_flange"](
        {
            "sketch_name": sketch.data,
            "thickness_mm": 1.2,
            "bend_radius_mm": 1.0,
            "depth_mm": A,
            "k_factor": 0.32,
        }
    )
    assert base["status"] == "success", base
    k = 2.2 * (1 - 0.7071067811865476)  # a point on each outer bend arc
    for z in (0, A):
        chain = [[C / 2, 0, z], [k, k, z], [0, B / 2, z], [k, B - k, z], [C / 2, B, z]]
        end = await t["add_miter_flange"](
            {
                "edge_points_mm": chain,
                "profile_mm": [[C, 0, z], [C, D, z]],
                "gap_mm": 0.5,
                "trim_side_bends": True,
            }
        )
        assert end["status"] == "success", end
    assert (await t["create_sketch"]({"plane": "Right"}))["status"] == "success"
    lo, hi = -50.0, -30.0
    pts = [
        (lo + 2.5, 30), (hi - 2.5, 30), (hi, 35), (hi, 65),
        (hi - 2.5, 70), (lo + 2.5, 70), (lo, 65), (lo, 35),
    ]  # fmt: skip
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        line = {"x1": p[0], "y1": p[1], "x2": q[0], "y2": q[1]}
        assert (await t["add_line"](line))["status"] == "success"
    await t["exit_sketch"]()
    cut = await t["create_cut_extrude"]({"depth": 10, "end_condition": "ThroughAll"})
    assert cut["status"] == "success", cut


@pytest.mark.asyncio
async def test_sheet_metal_benchmark_q6_hems_inset_2_mm(scratch):
    """Q6 with its 2 mm insets weighs the key's 138.13 g and still flattens."""
    adapter = scratch.adapter
    t = await _all_tools(adapter)
    await _q6_part(adapter, t)

    for z in (1.2, A - 1.2):
        hem = await t["add_hem"](
            {
                "edge_points_mm": [[D, B / 2, z]],
                "hem_type": "open",
                "length_mm": 10,
                "gap_mm": 1.0,
                "position": "inside",
                "inset_start_mm": 2,
                "inset_end_mm": 2,
            }
        )
        _show(adapter)
        evidence(f"add_hem open 10 mm, gap 1, inset 2 + 2, z={z}", hem)
        assert hem["status"] == "success", hem
        data = hem["data"]
        assert data["width_route"] == "split_line"
        (first, last) = data["hem_edges_mm"][0]
        assert first == pytest.approx([D, 20.354, z], abs=0.01)
        assert last == pytest.approx([D, 89.646, z], abs=0.01)
        added = data["volume_after_mm3"] - data["volume_before_mm3"]
        assert added == pytest.approx(836.14, abs=0.05)

    verify = await t["verify_model"]({})
    assert verify["measured"]["bounding_box_mm"]["size"] == pytest.approx(
        [C, B, A], abs=0.01
    )
    material = await t["set_material"]({"material_name": "1060 Alloy"})
    assert material["status"] == "success", material
    mass = await t["get_mass_properties"]()
    grams = mass["mass_properties"]["mass"]["value"] * 1000
    evidence("sheet metal benchmark Q6 mass (g), key 138.13", round(grams, 3))
    assert grams == pytest.approx(138.13, abs=0.05)

    flat = await t["set_sheet_metal_flat"]({"flat": True})
    _show(adapter)
    evidence("set_sheet_metal_flat true", flat)
    assert flat["status"] == "success", flat


async def _plate(adapter: Any, t: dict[str, Any]) -> None:
    """A 100 x 60 x 1.2 mm plate on Top, its top face at y = 0."""
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Top")
    assert (await adapter.add_rectangle(-50, -30, 50, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await t["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 1.2, "bend_radius_mm": 1}
    )
    assert base["status"] == "success", base


@pytest.mark.asyncio
async def test_hem_miter_gap_where_two_hems_meet(scratch):
    """Closed hems on two adjacent edges, one feature, 1 mm apart at the corner."""
    adapter = scratch.adapter
    t = await _all_tools(adapter)
    await _plate(adapter, t)

    hem = await t["add_hem"](
        {
            "edge_points_mm": [[0, 0, -30], [50, 0, 0]],
            "hem_type": "closed",
            "length_mm": 6,
            "miter_gap_mm": 1,
        }
    )
    _show(adapter)
    evidence("add_hem closed 6 mm on two edges, miter_gap 1", hem)
    assert hem["status"] == "success", hem
    data = hem["data"]
    assert data["width_route"] == "full_edge"
    assert data["miter_gap_mm"] == 1.0
    added = data["volume_after_mm3"] - data["volume_before_mm3"]
    evidence("volume added (mm3): 1008.31 with the gap, 1018.49 without", added)
    assert added == pytest.approx(1008.31, abs=0.05)


def _feature_names(adapter: Any) -> list[str]:
    result = adapter._handle_com_operation(
        "feature_names", lambda: [str(f.Name) for f in adapter._sm_top_features()]
    )
    assert result.is_success, result.error
    return result.data


@pytest.mark.asyncio
async def test_hem_width_refusals_leave_the_part_unchanged(scratch):
    adapter = scratch.adapter
    t = await _all_tools(adapter)
    await _plate(adapter, t)
    before = _feature_names(adapter)

    too_long = await t["add_hem"](
        {
            "edge_points_mm": [[0, 0, -30]],
            "length_mm": 6,
            "inset_start_mm": 60,
            "inset_end_mm": 40,
        }
    )
    evidence("add_hem insets 60 + 40 on a 100 mm edge", too_long)
    assert too_long["status"] == "error"
    assert too_long["error_type"] == "invalid_input"
    assert "less than the edge's length" in too_long["message"]

    negative = await t["add_hem"](
        {"edge_points_mm": [[0, 0, -30]], "length_mm": 6, "inset_end_mm": -1}
    )
    evidence("add_hem inset_end_mm -1", negative)
    assert negative["status"] == "error"

    after = _feature_names(adapter)
    assert after == before
