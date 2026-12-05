"""The sketch fillet, chamfer and split tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.sketching import (
    SketchChamferInput,
    SketchFilletInput,
    SketchSplitInput,
    register_sketching_tools,
)


def test_inputs_validate() -> None:
    fillet = SketchFilletInput(entity=" Line_1 ", other="Line_2", radius_mm=5)
    assert (fillet.entity, fillet.radius_mm) == ("Line_1", 5.0)
    chamfer = SketchChamferInput(entity="A", other="B", distance_mm=5)
    assert chamfer.angle_deg is None and chamfer.distance2_mm is None
    assert SketchSplitInput(entity="A", point_mm=[1, 2]).point_mm == [1.0, 2.0]
    for model, kwargs in (
        (SketchFilletInput, {"entity": "A", "other": "B", "radius_mm": 0}),
        (SketchFilletInput, {"entity": "A", "other": "", "radius_mm": 1}),
        (
            SketchChamferInput,
            {
                "entity": "A",
                "other": "B",
                "distance_mm": 5,
                "angle_deg": 30,
                "distance2_mm": 2,
            },
        ),
        (
            SketchChamferInput,
            {"entity": "A", "other": "B", "distance_mm": 5, "angle_deg": 95},
        ),
        (SketchSplitInput, {"entity": "A", "point_mm": [1]}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_sketching_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    right = (await mock_adapter.add_line(60, 0, 60, 40)).data
    top = (await mock_adapter.add_line(60, 40, 0, 40)).data
    left = (await mock_adapter.add_line(0, 40, 0, 0)).data

    fillet = await tools["sketch_fillet"](
        {"entity": right, "other": top, "radius_mm": 10}
    )
    chamfer = await tools["sketch_chamfer"](
        {"entity": left, "other": top, "distance_mm": 5}
    )
    split = await tools["sketch_split"]({"entity": right, "point_mm": [60, 10]})
    apart = await tools["sketch_fillet"](
        {"entity": right, "other": left, "radius_mm": 2}
    )

    assert fillet["message"].startswith(f"Filleted {right} and {top} (R10)")
    assert chamfer["message"].startswith(f"Chamfered {left} and {top}")
    assert split["message"].startswith(f"Split {right}")
    assert apart["status"] == "error" and apart["error_type"] == "operation_failed"
    assert "a fillet or chamfer two entities meeting" in apart["hint"]
