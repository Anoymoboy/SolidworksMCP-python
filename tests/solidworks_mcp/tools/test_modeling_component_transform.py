"""insert_component placement and the component transform tools on the mock."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.modeling import (
    GetComponentTransformInput,
    InsertComponentInput,
    SetComponentTransformInput,
    register_modeling_tools,
)


def test_inputs_validate() -> None:
    assert InsertComponentInput(file_path="a.sldprt").anchor == "center"
    assert (
        SetComponentTransformInput(component="a-1", rotation=[0, 0, 90]).position
        is None
    )
    for model, kwargs in (
        (InsertComponentInput, {"file_path": "a", "rotation": [1, 2]}),
        (InsertComponentInput, {"file_path": "a", "anchor": "corner"}),
        (GetComponentTransformInput, {"component": " "}),
        (SetComponentTransformInput, {"component": " ", "position": [1, 2, 3]}),
        (SetComponentTransformInput, {"component": "a-1", "position": [1, 2]}),
        (SetComponentTransformInput, {"component": "a-1", "rotation": [1]}),
        (SetComponentTransformInput, {"component": "a-1"}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()

    inserted = await tools["insert_component"](
        {
            "file_path": "block.sldprt",
            "x": 50,
            "rotation": [0, 0, 90],
            "anchor": "origin",
        }
    )
    read = await tools["get_component_transform"]({"component": "component-1"})
    moved = await tools["set_component_transform"](
        {"component": "component-1", "position": [0, 0, 0]}
    )

    assert inserted["component"]["transform"]["origin_mm"] == [50.0, 0.0, 0.0]
    assert read["message"] == (
        "component-1 has its origin at [50.0, 0.0, 0.0] mm, turned [0.0, 0.0, 90.0] degrees"
    )
    assert moved["transform"]["center_mm"] == [0.0, 0.0, 0.0]
    assert moved["message"].startswith("Moved component-1: origin at")


@pytest.mark.asyncio
async def test_a_held_component_says_so(mcp_server, mock_config) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    class _Real:
        async def set_component_transform(self, *args: Any) -> AdapterResult[Any]:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={"component": "b-1", "moved_as_asked": False},
            )

    await register_modeling_tools(mcp_server, _Real(), mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}

    held = await tools["set_component_transform"](
        {"component": "b-1", "rotation": [0, 0, 90]}
    )

    assert held["message"] == "b-1 did not move as asked: its mates hold it"
