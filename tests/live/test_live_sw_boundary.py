"""Boundary solids measured in fresh parts owned by the scratch fixture."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from tests.live.evidence import evidence
from tests.live.test_live_sw_surfacing import _ok, _sketch, _tools


async def _circle(adapter: Any, offset: float) -> None:
    plane = "Top"
    if offset:
        made = await adapter.create_reference_plane("Top Plane", offset=offset)
        assert made.is_success, made.error
        plane = made.data["name"]

    async def draw() -> None:
        assert (await adapter.add_circle(0, 0, 20)).is_success

    await _sketch(adapter, plane, draw)


@pytest.mark.asyncio
async def test_boundary_boss_cylinder(scratch) -> None:
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    await _circle(adapter, 0)
    await _circle(adapter, 50)
    data = _ok(
        await tools["create_boundary_boss"]({"direction1": ["Sketch1", "Sketch2"]})
    )
    evidence("Boundary boss cylinder (mm³)", data)
    assert data["feature"] == "Boundary1"
    assert data["feature_type"]
    (body,) = data["solid_bodies"]
    assert body["volume_mm3"] == pytest.approx(62831.9, abs=10)
    assert data["volume_change_mm3"] == pytest.approx(62831.9, abs=10)


@pytest.mark.asyncio
async def test_boundary_cut_in_block(scratch) -> None:
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    await _sketch(adapter, "Top", lambda: adapter.add_rectangle(-50, -50, 50, 50))
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=60))).is_success
    await _circle(adapter, 10)
    await _circle(adapter, 50)
    data = _ok(
        await tools["create_boundary_cut"]({"direction1": ["Sketch2", "Sketch3"]})
    )
    evidence("Boundary cut in 100 x 100 x 60 mm block (mm³)", data)
    assert data["feature"] == "Boundary-Cut1"
    assert data["feature_type"]
    (body,) = data["solid_bodies"]
    assert body["volume_mm3"] == pytest.approx(600000 - 50265.5, abs=10)
    assert data["volume_change_mm3"] == pytest.approx(-50265.5, abs=10)
