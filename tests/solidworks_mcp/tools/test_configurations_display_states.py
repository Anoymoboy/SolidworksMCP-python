"""The display state tools and the derived configuration option on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.configurations import (
    AddConfigurationInput,
    DisplayStateNameInput,
    RenameDisplayStateInput,
    register_configuration_tools,
)

FIRST = "<Default>_Display State 1"


def test_inputs_validate() -> None:
    assert DisplayStateNameInput(name=" Blue ").name == "Blue"
    renamed = RenameDisplayStateInput(name="Blue", new_name=" Red ")
    assert (renamed.name, renamed.new_name) == ("Blue", "Red")
    derived = AddConfigurationInput(name="L", derived=True, comment="c")
    assert derived.derived is True and derived.comment == "c"
    for model, kwargs in (
        (DisplayStateNameInput, {"name": " "}),
        (RenameDisplayStateInput, {"name": "Blue", "new_name": ""}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_configuration_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    child = await tools["add_configuration"]({"name": "Long", "derived": True})
    await tools["activate_configuration"]({"name": "Default"})
    listed = await tools["list_display_states"]()
    added = await tools["add_display_state"]({"name": "Painted"})
    renamed = await tools["rename_display_state"](
        {"name": "Painted", "new_name": "Blue"}
    )
    applied = await tools["apply_display_state"]({"name": FIRST})
    unknown = await tools["apply_display_state"]({"name": "Red"})
    exists = await tools["add_display_state"]({"name": "blue"})

    assert child["message"].startswith("Added configuration Long, a child of Default")
    assert child["data"]["parent"] == "Default"
    assert listed["message"] == (
        f"The display states of Default: {FIRST}; active {FIRST}"
    )
    assert added["message"] == (
        f"Added Painted: display states of Default: Painted, {FIRST}; active Painted"
    )
    assert renamed["message"].startswith("Renamed Painted to Blue:")
    assert applied["message"].startswith(f"Applied {FIRST} (was Blue):")
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
    assert "list_display_states" in unknown["hint"]
    assert exists["status"] == "error" and exists["error_type"] == "invalid_input"
