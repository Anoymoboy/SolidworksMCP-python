"""The revolved, swept and lofted cut tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.part_features import (
    CreateCutLoftInput,
    CreateCutRevolveInput,
    CreateCutSweepInput,
    register_part_feature_tools,
)


def test_inputs_validate() -> None:
    assert CreateCutRevolveInput().angle_deg == 360.0
    assert CreateCutRevolveInput(sketch=" Sketch2 ").sketch == "Sketch2"
    sweep = CreateCutSweepInput(path=" P ", circular_diameter_mm=6)
    assert (sweep.path, sweep.profile, sweep.circular_diameter_mm) == ("P", None, 6.0)
    assert CreateCutLoftInput(profiles=["A", "B"]).profiles == ["A", "B"]
    for model, kwargs in (
        (CreateCutRevolveInput, {"angle_deg": 0}),
        (CreateCutRevolveInput, {"sketch": ""}),
        (CreateCutSweepInput, {"path": "P", "profile": "Q", "circular_diameter_mm": 6}),
        (CreateCutLoftInput, {"profiles": ["A"]}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_part_feature_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 10, 10)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=10))
    for _ in range(2):
        await mock_adapter.create_sketch("Front")
        await mock_adapter.exit_sketch()

    revolve = await tools["create_cut_revolve"]({})
    sweep = await tools["create_cut_sweep"]({"path": "Sketch2"})
    loft = await tools["create_cut_loft"]({"profiles": ["Sketch2", "Sketch3"]})
    unknown = await tools["create_cut_loft"]({"profiles": ["Sketch2", "Sketch9"]})

    assert revolve["message"] == "Cut by revolving: Cut-Revolve1 (-100.000 mm³)"
    assert sweep["data"]["profile"] == "Sketch3"
    assert loft["message"].startswith("Cut by lofting: Cut-Loft1")
    assert "measured_change" in loft
    assert unknown["status"] == "error" and unknown["error_type"] == "invalid_input"
    assert "lofted cut takes two" in unknown["hint"]
