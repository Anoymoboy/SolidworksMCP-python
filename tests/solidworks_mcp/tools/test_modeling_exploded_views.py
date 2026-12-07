"""The exploded view tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.modeling import (
    AddExplodeStepInput,
    SetExplodedInput,
    register_modeling_tools,
)


def test_inputs_validate() -> None:
    step = AddExplodeStepInput(components=[" b-1 "], axis="+Z", distance_mm=5)
    assert (step.components, step.axis) == (["b-1"], "z")
    assert SetExplodedInput(exploded=False).exploded is False
    for kwargs in (
        {"components": [], "axis": "x", "distance_mm": 1},
        {"components": ["b-1"], "axis": "w", "distance_mm": 1},
        {"components": ["b-1"], "axis": "x", "distance_mm": 0},
    ):
        with pytest.raises(ValueError):
            AddExplodeStepInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    await mock_adapter.insert_component("block.SLDPRT", 0, 0, 0)
    b = (await mock_adapter.list_components()).data[0]

    empty = await tools["list_explode_steps"]()
    added = await tools["add_explode_step"](
        {"components": [b], "axis": "x", "distance_mm": 30}
    )
    collapsed = await tools["set_exploded"]({"exploded": False})
    exploded = await tools["set_exploded"]({"exploded": True})
    deleted = await tools["delete_explode_step"]({"name": "Explode Step1"})
    unknown = await tools["delete_explode_step"]({"name": "Nope"})

    assert empty["message"] == "Explode steps: no steps; collapsed"
    assert (
        added["message"]
        == f"Explode step added: Explode Step1: {b} 30.0 mm; exploded (Exploded View1)"
    )
    assert collapsed["message"].endswith("; collapsed (Exploded View1)")
    assert exploded["message"].startswith("Exploded:")
    assert (
        deleted["message"]
        == "Deleted Explode Step1: no steps; exploded (Exploded View1)"
    )
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"


@pytest.mark.asyncio
async def test_auto_explode(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    await mock_adapter.insert_component("block.SLDPRT", 0, 0, 0)
    await mock_adapter.insert_component("block.SLDPRT", 0.05, 0, 0)
    second = (await mock_adapter.list_components()).data[1]

    done = await tools["auto_explode"]()
    again = await tools["auto_explode"]()

    assert done["message"].startswith(f"Exploded automatically; moved {second}:")
    assert done["data"]["moved"] == [second]
    assert again["status"] == "error" and again["error_type"] == "invalid_input"
    assert "delete_explode_step" in again["message"]
