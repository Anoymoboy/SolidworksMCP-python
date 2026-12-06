"""The component pattern and mirror tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.modeling import (
    MirrorComponentsInput,
    PatternComponentsCircularInput,
    PatternComponentsLinearInput,
    register_modeling_tools,
)


def test_inputs_validate() -> None:
    assert (
        MirrorComponentsInput(components=[" a-1 "], plane=" Top Plane ").plane
        == "Top Plane"
    )
    for model, kwargs in (
        (
            PatternComponentsLinearInput,
            {
                "components": ["a"],
                "edge_point_mm": [0, 0, 0],
                "count": 1,
                "spacing_mm": 5,
            },
        ),
        (
            PatternComponentsLinearInput,
            {
                "components": ["a"],
                "edge_point_mm": [0, 0, 0],
                "count": 2,
                "spacing_mm": 0,
            },
        ),
        (
            PatternComponentsCircularInput,
            {"components": ["a"], "axis_edge_point_mm": [0, 0], "count": 2},
        ),
        (MirrorComponentsInput, {"components": [], "plane": "Top Plane"}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    await mock_adapter.insert_component("block.sldprt")

    linear = await tools["pattern_components_linear"](
        {
            "components": ["component-1"],
            "edge_point_mm": [0, 15, 10],
            "count": 2,
            "spacing_mm": 60,
        }
    )
    circular = await tools["pattern_components_circular"](
        {"components": ["component-1"], "axis_edge_point_mm": [20, 15, 0], "count": 2}
    )
    mirrored = await tools["mirror_components"](
        {"components": ["component-1"], "plane": "Right Plane"}
    )
    unknown = await tools["mirror_components"](
        {"components": ["x"], "plane": "Right Plane"}
    )

    assert linear["message"] == "Patterned component-1: component-2"
    assert circular["message"] == "Patterned component-1: component-3"
    assert mirrored["message"] == "Mirrored component-1: component-4"
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"


@pytest.mark.asyncio
async def test_centres_in_the_message(mcp_server, mock_config) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    class _Real:
        async def mirror_components(self, *args: Any) -> AdapterResult[Any]:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={"seed": ["b-1"], "added": {"b-2": [-50.0, 0.0, 0.0]}},
            )

    await register_modeling_tools(mcp_server, _Real(), mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}

    made = await tools["mirror_components"](
        {"components": ["b-1"], "plane": "Right Plane"}
    )

    assert made["message"] == "Mirrored b-1: b-2 at [-50.0, 0.0, 0.0] mm"
