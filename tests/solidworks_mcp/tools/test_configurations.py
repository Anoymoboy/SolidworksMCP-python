"""The configuration tools on the mock adapter (add-configurations-equations)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.configurations import (
    AddConfigurationInput,
    ConfigurationNameInput,
    register_configuration_tools,
)


def test_inputs_validate() -> None:
    assert AddConfigurationInput(name=" Long ").name == "Long"
    assert AddConfigurationInput(name="L", copy_from=" Default ").copy_from == "Default"
    assert ConfigurationNameInput(name=" Long ").name == "Long"
    for model, kwargs in (
        (AddConfigurationInput, {"name": ""}),
        (AddConfigurationInput, {"name": "L", "copy_from": " "}),
        (ConfigurationNameInput, {"name": "  "}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    count = await register_configuration_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    added = await tools["add_configuration"]({"name": "Long"})
    exists = await tools["add_configuration"]({"name": "long"})
    shown = await tools["activate_configuration"]({"name": "Default"})
    unknown = await tools["activate_configuration"]({"name": "Nope"})
    active = await tools["delete_configuration"]({"name": "Default"})
    deleted = await tools["delete_configuration"]({"name": "Long"})

    assert count == 12
    assert added["message"] == (
        "Added configuration Long, a copy of Default: configurations Default, "
        "Long; active Long"
    )
    assert added["data"]["active"] == "Long"
    assert exists["status"] == "error" and exists["error_type"] == "invalid_input"
    assert shown["message"] == (
        "Activated Default (was Long): configurations Default, Long; active Default"
    )
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
    assert "list_configurations" in unknown["hint"]
    assert active["status"] == "error" and "activate another first" in active["message"]
    assert deleted["message"] == (
        "Deleted configuration Long: configurations Default; active Default"
    )
