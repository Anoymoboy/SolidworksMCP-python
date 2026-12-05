"""Shell, draft and rib (add-part-features), checked on real SolidWorks.

Blocks are built with the adapter's own tools; the features go through the
MCP tools as an agent would call them, and each volume is checked against a
hand value:

- a 50 x 40 x 30 mm block shelled 2 mm inward with its top removed keeps
  50·40·30 − 46·36·28 = 13 632 mm³ (0.5 %); a 15 mm wall is refused;
- a 40 x 40 x 20 mm block with its four sides drafted 5° about its bottom
  face, leaning in (`reverse`), becomes the frustum 20/3 (A1 + A2 +
  sqrt(A1 A2)) with A1 = 40², A2 = (40 − 2·20·tan 5°)², 29 282 mm³ (0.5 %);
- an L of two 5 mm plates gets a 3 mm rib from a line across the inside
  corner making a 20 x 20 mm triangle: +600 mm³ (2 %);
- a 100 x 40 x 5 mm plate with a 6 mm hole at (10, 20): 4 at 20 mm along
  the Right Plane's normal removes 3 more holes, 3·π·3²·5 = 424.1 mm³
  (0.5 %); a 4 x 2 grid along the bottom edge and the Top Plane 7 more;
  along an X axis that points -X the instances fall off the plate, so the
  pattern is refused and `reverse` makes it; an unknown seed is refused.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_part_features.py::test_shell_an_open_box

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.modeling import register_modeling_tools
    from solidworks_mcp.tools.part_features import register_part_feature_tools

    mcp = FastMCP("part-features-live")
    await register_modeling_tools(mcp, adapter, {})
    await register_part_feature_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _block(
    adapter: Any, plane: str, rect: tuple[float, ...], depth: float
) -> None:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_sketch(plane)).is_success
    assert (await adapter.add_rectangle(*rect)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=depth))
    assert made.is_success, made.error


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_shell_an_open_box(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Top", (-25, -20, 25, 20), 30)

    thick = await _call(
        tools["add_shell"],
        {"faces_to_remove": [[0.0, 30.0, 0.0]], "thickness_mm": 15},
        "add_shell 15 mm (refused)",
    )
    assert thick["status"] == "error" and "leaves no hollow" in thick["message"]

    shell = await _call(
        tools["add_shell"],
        {"faces_to_remove": [[0.0, 30.0, 0.0]], "thickness_mm": 2},
        "add_shell 2 mm, top open",
    )
    assert shell["status"] == "success", shell
    after = shell["data"]["change"]["volume_after_mm3"]
    evidence("shell vs hand", {"volume_mm3": after, "hand_mm3": 13632.0})
    assert after == pytest.approx(13632.0, rel=0.005)
    assert shell["measured_change"]["volume_after_mm3"] == pytest.approx(
        after, rel=1e-6
    )


@pytest.mark.asyncio
async def test_draft_a_block(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Top", (-20, -20, 20, 20), 20)

    draft = await _call(
        tools["add_draft"],
        {
            "faces": [
                [20.0, 10.0, 0.0],
                [-20.0, 10.0, 0.0],
                [0.0, 10.0, 20.0],
                [0.0, 10.0, -20.0],
            ],
            "neutral": [0.0, 0.0, 0.0],
            "angle_deg": 5,
            "reverse": True,
        },
        "add_draft 5 deg, leaning in",
    )
    assert draft["status"] == "success", draft
    top = 40 - 2 * 20 * math.tan(math.radians(5))
    hand = 20 / 3 * (1600 + top * top + 40 * top)
    after = draft["data"]["change"]["volume_after_mm3"]
    evidence("draft vs hand", {"volume_mm3": after, "hand_mm3": hand})
    assert draft["data"]["material"] == "removed"
    assert after == pytest.approx(hand, rel=0.005)


@pytest.mark.asyncio
async def test_rib_in_a_corner(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Front", (0, 0, 60, 5), 40)
    await _block(adapter, "Front", (0, 5, 5, 60), 40)
    plane = await adapter.create_reference_plane("Front Plane", offset=20)
    assert plane.is_success, plane.error
    assert (await adapter.create_sketch(plane.data["name"])).is_success
    assert (await adapter.add_line(5, 25, 25, 5)).is_success
    assert (await adapter.exit_sketch()).is_success

    rib = await _call(tools["add_rib"], {"thickness_mm": 3}, "add_rib 3 mm")
    assert rib["status"] == "success", rib
    delta = rib["data"]["change"]["volume_delta_mm3"]
    evidence("rib vs hand", {"delta_mm3": delta, "hand_mm3": 600.0})
    assert delta == pytest.approx(600.0, rel=0.02)


_HOLE_MM3 = math.pi * 3**2 * 5


async def _plate_with_hole(adapter: Any) -> str:
    """A 100 x 40 x 5 mm plate (Front Plane, +Z) with a 6 mm hole; the cut's name."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    await _block(adapter, "Front", (0, 0, 100, 40), 5)
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_circle(10, 20, 3)).is_success
    assert (await adapter.exit_sketch()).is_success
    cut = await adapter.create_cut_extrude(
        ExtrusionParameters(depth=5, end_condition="ThroughAllBoth")
    )
    assert cut.is_success, cut.error
    return str(cut.data.name)


@pytest.mark.asyncio
async def test_pattern_a_row_of_holes(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    seed = await _plate_with_hole(adapter)

    unknown = await _call(
        tools["pattern_linear"],
        {
            "features": ["Nope-9"],
            "direction": "Right Plane",
            "count": 4,
            "spacing_mm": 20,
        },
        "pattern_linear unknown seed (refused)",
    )
    assert unknown["status"] == "error" and "Nope-9" in unknown["message"]
    row = await _call(
        tools["pattern_linear"],
        {"features": [seed], "direction": "Right Plane", "count": 4, "spacing_mm": 20},
        "pattern_linear 4 at 20 mm",
    )
    assert row["status"] == "success", row
    delta = row["data"]["change"]["volume_delta_mm3"]
    evidence("row vs hand", {"delta_mm3": delta, "hand_mm3": -3 * _HOLE_MM3})
    assert delta == pytest.approx(-3 * _HOLE_MM3, rel=0.005)


@pytest.mark.asyncio
async def test_pattern_a_grid_of_holes(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    seed = await _plate_with_hole(adapter)

    grid = await _call(
        tools["pattern_linear"],
        {
            "features": [seed],
            "direction": [50.0, 0.0, 0.0],
            "count": 4,
            "spacing_mm": 20,
            "direction2": "Top Plane",
            "count2": 2,
            "spacing2_mm": 15,
        },
        "pattern_linear 4 x 2 grid",
    )
    assert grid["status"] == "success", grid
    assert grid["data"]["instances"] == 8
    delta = grid["data"]["change"]["volume_delta_mm3"]
    evidence("grid vs hand", {"delta_mm3": delta, "hand_mm3": -7 * _HOLE_MM3})
    assert delta == pytest.approx(-7 * _HOLE_MM3, rel=0.005)


@pytest.mark.asyncio
async def test_pattern_along_an_axis_needs_reverse(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    seed = await _plate_with_hole(adapter)
    axis = (await adapter.create_axis("x")).data["name"]

    off = await _call(
        tools["pattern_linear"],
        {"features": [seed], "direction": axis, "count": 4, "spacing_mm": 20},
        "pattern_linear along the axis (off the plate)",
    )
    assert off["status"] == "error" and off["error_type"] == "feature_not_built"
    assert "reverse" in off["message"]
    back = await _call(
        tools["pattern_linear"],
        {
            "features": [seed],
            "direction": axis,
            "count": 4,
            "spacing_mm": 20,
            "reverse": True,
        },
        "pattern_linear along the axis, reversed",
    )
    assert back["status"] == "success", back
    assert back["data"]["change"]["volume_delta_mm3"] == pytest.approx(
        -3 * _HOLE_MM3, rel=0.005
    )
