"""Routing schemas, registration and boundary errors."""

from unittest.mock import AsyncMock

import pytest
from fastmcp import FastMCP
from pydantic import ValidationError

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter
from solidworks_mcp.adapters.solidworks.routing import UNAVAILABLE
from solidworks_mcp.tools.modeling import CreateRouteInput, register_modeling_tools


@pytest.mark.parametrize(
    "bad",
    [
        {"points_mm": p}
        for p in (
            [],
            [[1]],
            [[True, 1, 2]],
            [[1, 2, 3, 4]],
            [[1, 2, float("inf")]],
            [[1, "2", 3]],
        )
    ]
    + [
        {"connector_path": "a.txt"},
        {"relative_to_stub": 1},
        {"extra": 1},
        {"end_component": 1},
        {"end_component": ""},
    ],
)
def test_strict(bad):
    with pytest.raises(ValidationError):
        CreateRouteInput.model_validate(
            {"connector_path": "a.sldprt", "points_mm": [[1, 2, 3]], **bad}
        )


@pytest.mark.asyncio
async def test_tools(tmp_path):
    mcp = FastMCP("routing")
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await register_modeling_tools(mcp, adapter, {})
    tools = {tool.name: tool.fn for tool in await mcp.list_tools()}
    create, read = tools["create_route"], tools["list_routes"]
    await adapter.create_assembly()
    assert "No cable routes" in (await read())["message"]
    path = tmp_path / "connector.SLDASM"
    path.touch()
    request = {
        "connector_path": str(path),
        "points_mm": [[1, 2, 3]],
        "relative_to_stub": False,
    }
    assert "save the assembly first" in (await create(request))["message"]
    await adapter.save_file(str(tmp_path / "a.sldasm"))
    made = await create(request)
    assert made["data"]["points_mm"] == [[1, 2, 3]]
    assert (await read())["data"]["routes"][0]["component"] == made["data"]["component"]
    missing = await create({**request, "end_component": "absent-1"})
    assert missing["error_type"] == "invalid_input"
    assert "absent-1" in missing["message"]
    assert "list_components" in missing["hint"]
    inserted = await adapter.insert_component(str(path), 200, 50, 0, anchor="origin")
    connected = await create({**request, "end_component": inserted.data["component"]})
    assert connected["data"]["end_stub_mm"] == [200, 50, -33.71]
    adapter.create_route = AsyncMock(
        return_value=AdapterResult(status=AdapterResultStatus.ERROR, error=UNAVAILABLE)
    )
    failed = await create(request)
    assert failed["error_type"] == "routing_unavailable"
    assert "Start Up" in failed["hint"]
