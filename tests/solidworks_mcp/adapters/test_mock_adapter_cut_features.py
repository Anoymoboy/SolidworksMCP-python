"""Mock-adapter parity for revolved, swept and lofted cuts."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter
from solidworks_mcp.adapters.solidworks import cut_features as cf


async def _part(sketches: int = 3) -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    for _ in range(sketches):
        await adapter.create_sketch("Front")
        await adapter.exit_sketch()
    return adapter


@pytest.mark.asyncio
async def test_cuts() -> None:
    adapter = await _part()

    revolve = await adapter.create_cut_revolve()
    named = await adapter.create_cut_revolve(90, "Sketch1", True, True)
    sweep = await adapter.create_cut_sweep("Sketch1")
    circle = await adapter.create_cut_sweep("Sketch1", circular_diameter_mm=6)
    loft = await adapter.create_cut_loft(["Sketch2", "Sketch3"])
    helix = await adapter.create_helix("Sketch1", revolutions=5, pitch_mm=4)
    thread = await adapter.create_cut_sweep(helix.data["feature"], "Sketch2")

    assert (
        revolve.data["name"] == "Cut-Revolve1" and revolve.data["sketch"] == "Sketch3"
    )
    assert revolve.data["change"]["volume_delta_mm3"] == -100.0
    assert named.data["name"] == "Cut-Revolve2" and named.data["reverse"] is True
    assert sweep.data["profile"] == "Sketch3" and sweep.data["name"] == "Cut-Sweep1"
    assert circle.data["profile"] is None and circle.data["circular_diameter_mm"] == 6.0
    assert thread.data["path"] == "Helix/Spiral1" and thread.data["profile"] == (
        "Sketch2"
    )
    assert loft.data == {
        "name": "Cut-Loft1",
        "profiles": ["Sketch2", "Sketch3"],
        "change": loft.data["change"],
    }


@pytest.mark.asyncio
async def test_cut_refusals() -> None:
    adapter = await _part()
    empty = await _part(0)
    one = await _part(1)
    drawing = MockSolidWorksAdapter({})
    await drawing.connect()
    await drawing.create_drawing()

    results = [
        await adapter.create_cut_revolve(400),
        await adapter.create_cut_revolve(sketch="Sketch9"),
        await empty.create_cut_revolve(),
        await adapter.create_cut_sweep("Sketch1", "Sketch2", 6),
        await one.create_cut_sweep("Sketch1"),
        await adapter.create_cut_sweep("Sketch9"),
        await adapter.create_cut_loft(["Sketch1"]),
        await adapter.create_cut_loft(["Sketch1", "Sketch8"]),
        await drawing.create_cut_loft(["Sketch1", "Sketch2"]),
        await drawing.create_cut_sweep("Sketch1", circular_diameter_mm=6),
        await adapter.create_cut_sweep("Sketch1", "Sketch9"),
    ]

    assert "angle_deg must be more than 0" in (results[0].error or "")
    assert "No sketch 'Sketch9' for the revolved cut" in (results[1].error or "")
    assert results[2].error == cf.NO_REVOLVE_SKETCH
    assert "not both" in (results[3].error or "")
    assert results[4].error == cf.NO_SWEEP_PROFILE
    assert results[5].error == (
        "No sketch or curve 'Sketch9' for the swept cut's path "
        "(sketches: Sketch1, Sketch2, Sketch3; curves: none)."
    )
    assert "two or more" in (results[6].error or "")
    assert "No sketch 'Sketch8' for the lofted cut" in (results[7].error or "")
    assert "needs an active" in (results[8].error or "")
    assert "needs an active" in (results[9].error or "")
    assert "No sketch 'Sketch9' for the swept cut" in (results[10].error or "")
