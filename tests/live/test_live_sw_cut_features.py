r"""Revolved, swept and lofted cuts (add-cut-features), on real SolidWorks.

Parts are built with the adapter's own tools; the cuts go through the MCP
tools as an agent would call them, and each is judged by the volume it
removes against a hand value:

- a 10 mm wide, 2 mm deep groove turned into a 20 mm shaft (revolved about
  its axis): pi (10^2 - 8^2) 10 = 1130.97 mm^3;
- a 6 mm circle swept along the bottom front edge of a 60 x 40 x 20 mm
  block, from a profile sketch and again as a circular profile: a quarter
  cylinder, pi 3^2 60 / 4 = 424.12 mm^3;
- a lofted pocket from a 20 mm square on the block's face to a 10 mm square
  10 mm in: the frustum 10/3 (400 + 100 + 200) = 2333.33 mm^3; a lofted cut
  that misses the part is refused and nothing is kept.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_cut_features.py::test_a_groove_in_a_shaft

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

    from solidworks_mcp.tools.part_features import register_part_feature_tools

    mcp = FastMCP("cut-features-live")
    await register_part_feature_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


async def _sketch(
    adapter: Any, plane: str, *draw: tuple[str, tuple[float, ...]]
) -> str:
    made = await adapter.create_sketch(plane)
    assert made.is_success, made.error
    for method, args in draw:
        assert (await getattr(adapter, method)(*args)).is_success
    closed = await adapter.exit_sketch()
    assert closed.is_success, closed.error
    from solidworks_mcp.adapters.solidworks.features import _profile_feature_names

    return _profile_feature_names(adapter)[-1]


async def _block(adapter: Any) -> None:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    await _sketch(adapter, "Front", ("add_rectangle", (0, 0, 60, 40)))
    made = await adapter.create_extrusion(ExtrusionParameters(depth=20))
    assert made.is_success, made.error


def _removed(reply: dict[str, Any]) -> float:
    return -reply["data"]["change"]["volume_delta_mm3"]


@pytest.mark.asyncio
async def test_a_groove_in_a_shaft(scratch):
    from solidworks_mcp.adapters.base import RevolveParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    await _sketch(
        adapter,
        "Front",
        ("add_rectangle", (0, 0, 60, 10)),
        ("add_centerline", (0, 0, 60, 0)),
    )
    assert (await adapter.create_revolve(RevolveParameters(angle=360))).is_success
    groove = await _sketch(
        adapter,
        "Front",
        ("add_rectangle", (20, 8, 30, 10)),
        ("add_centerline", (0, 0, 60, 0)),
    )

    cut = await _call(
        tools["create_cut_revolve"], {"sketch": groove}, "create_cut_revolve groove"
    )

    assert cut["status"] == "success", cut
    hand = math.pi * (10**2 - 8**2) * 10
    evidence("volume removed (hand: 1130.97 mm^3)", _removed(cut))
    assert _removed(cut) == pytest.approx(hand, abs=0.5)


@pytest.mark.asyncio
async def test_a_channel_along_an_edge(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _block(adapter)
    path = await _sketch(adapter, "Front", ("add_line", (0, 0, 60, 0)))
    profile = await _sketch(adapter, "Right", ("add_circle", (0, 0, 3)))

    swept = await _call(
        tools["create_cut_sweep"],
        {"path": path, "profile": profile},
        "create_cut_sweep with a 6 mm circle sketch",
    )
    circle = await _call(
        tools["create_cut_sweep"],
        {"path": path, "circular_diameter_mm": 8},
        "create_cut_sweep with an 8 mm circular profile",
    )

    hand = math.pi * 3**2 * 60 / 4
    assert swept["status"] == "success", swept
    evidence("volume removed (hand: 424.12 mm^3)", _removed(swept))
    assert _removed(swept) == pytest.approx(hand, abs=0.5)
    # The 8 mm circle takes the ring between 3 and 4 mm radius, a quarter of it.
    ring = math.pi * (4**2 - 3**2) * 60 / 4
    assert circle["status"] == "success", circle
    evidence("second cut removed (hand: 329.87 mm^3)", _removed(circle))
    assert _removed(circle) == pytest.approx(ring, abs=0.5)


@pytest.mark.asyncio
async def test_a_tapered_pocket(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _block(adapter)
    face = await _sketch(adapter, "Front", ("add_rectangle", (20, 10, 40, 30)))
    plane = await adapter.create_reference_plane("Front Plane", offset=10)
    assert plane.is_success, plane.error
    inner = await _sketch(
        adapter, plane.data["name"], ("add_rectangle", (25, 15, 35, 25))
    )
    outside = await _sketch(adapter, "Front", ("add_rectangle", (100, 100, 110, 110)))
    far = await _sketch(
        adapter, plane.data["name"], ("add_rectangle", (102, 102, 108, 108))
    )

    pocket = await _call(
        tools["create_cut_loft"], {"profiles": [face, inner]}, "create_cut_loft pocket"
    )
    missed = await _call(
        tools["create_cut_loft"],
        {"profiles": [outside, far]},
        "create_cut_loft outside the part",
    )

    assert pocket["status"] == "success", pocket
    hand = 10 / 3 * (400 + 100 + math.sqrt(400 * 100))
    evidence("volume removed (hand: 2333.33 mm^3)", _removed(pocket))
    assert _removed(pocket) == pytest.approx(hand, abs=0.5)
    assert missed["status"] == "error"
    assert missed["error_type"] == "feature_not_built", missed
