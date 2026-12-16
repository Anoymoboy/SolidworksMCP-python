"""Tool validation and replies for an in-context mold cavity."""

from __future__ import annotations

import pytest
from fastmcp import FastMCP

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter
from solidworks_mcp.tools.modeling import CreateMoldCavityInput, register_modeling_tools


@pytest.mark.parametrize(
    "changes",
    [
        {"mold_component": " "},
        {"core_components": []},
        {"core_components": [" "]},
        {"core_components": [" MOLD "]},
        {"scale_percent": -100},
        {"scale_percent": float("nan")},
        {"scale_percent": float("inf")},
        {"scale_about": "origin"},
    ],
)
def test_invalid_cavity(changes: dict) -> None:
    with pytest.raises(ValueError):
        CreateMoldCavityInput.model_validate(
            {"mold_component": "mold", "core_components": ["core"], **changes}
        )


@pytest.mark.asyncio
async def test_cavity_reply() -> None:
    mcp = FastMCP("cavity")
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await register_modeling_tools(mcp, adapter, {})
    cut = next(t.fn for t in await mcp.list_tools() if t.name == "create_mold_cavity")
    args = {"mold_component": " component-1 ", "core_components": ["component-2"]}
    await adapter.create_part()
    assert (await cut(args))["error_type"] == "wrong_document_type"
    await adapter.create_assembly()
    assert (await cut(args))["error_type"] == "not_found"
    await adapter.insert_component("block.sldprt")
    await adapter.insert_component("core.sldprt")
    result = await cut(args)
    assert result["status"] == "success" and "warning" not in result
    assert result["data"]["removed_mm3"] == 1000
    failed = await cut({**args, "scale_percent": 200})
    assert failed["error_type"] == "operation_failed"
