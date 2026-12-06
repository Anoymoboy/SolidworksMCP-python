"""The intersection curve tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.sketching import (
    SketchIntersectionCurveInput,
    register_sketching_tools,
)


def test_inputs_validate() -> None:
    made = SketchIntersectionCurveInput(face_points_mm=[[0, 0, 10]])
    assert made.face_points_mm == [[0.0, 0.0, 10.0]]
    with pytest.raises(ValueError):
        SketchIntersectionCurveInput(face_points_mm=[])


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_sketching_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Right")

    made = await tools["sketch_intersection_curve"]({"face_points_mm": [[0, 0, 10]]})

    assert made["message"].startswith("Added intersection curves: ")
    assert len(made["data"]["added"]) == 1
