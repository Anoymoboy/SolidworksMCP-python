"""The component configuration tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.modeling import (
    InsertComponentInput,
    SetComponentConfigurationInput,
    register_modeling_tools,
)


def test_inputs_validate() -> None:
    assert (
        InsertComponentInput(file_path="a.sldprt", configuration=" ").configuration
        is None
    )
    for kwargs in (
        {"component": " ", "configuration": "L"},
        {"component": "a-1", "configuration": " "},
    ):
        with pytest.raises(ValueError):
            SetComponentConfigurationInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()

    inserted = await tools["insert_component"](
        {"file_path": "C:/parts/block.SLDPRT", "configuration": "Long"}
    )
    switched = await tools["set_component_configuration"](
        {"component": inserted["component"]["component"], "configuration": "Default"}
    )
    unknown = await tools["set_component_configuration"](
        {"component": "component-1", "configuration": "Short"}
    )

    assert inserted["message"] == "Inserted component-1 showing Long"
    assert switched["message"] == "component-1 shows Default (was Long)"
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
