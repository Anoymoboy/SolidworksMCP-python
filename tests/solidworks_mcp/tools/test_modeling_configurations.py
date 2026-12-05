"""get_dimension / set_dimension with a configuration, on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.modeling import (
    GetDimensionInput,
    SetDimensionInput,
    register_modeling_tools,
)

DEPTH = "D1@Boss-Extrude1"


def test_inputs_normalise_the_configuration() -> None:
    assert GetDimensionInput(name=DEPTH, configuration=" Long ").configuration == "Long"
    assert GetDimensionInput(name=DEPTH).configuration is None
    assert (
        SetDimensionInput(name=DEPTH, value=1, configurations="ALL").configurations
        == "all"
    )
    assert SetDimensionInput(
        name=DEPTH, value=1, configurations="Long"
    ).configurations == ["Long"]
    assert SetDimensionInput(name=DEPTH, value=1).configurations is None
    with pytest.raises(ValueError):
        GetDimensionInput(name=DEPTH, configuration=" ")
    with pytest.raises(ValueError):
        SetDimensionInput(name=DEPTH, value=1, configurations=[])


@pytest.mark.asyncio
async def test_dimension_tools_per_configuration(
    mcp_server,
    mock_adapter,
    mock_config,  # noqa: ANN001
) -> None:
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.add_configuration("Long")
    await mock_adapter.activate_configuration("Default")

    set_long = await tools["set_dimension"](
        {"name": DEPTH, "value": 20, "configurations": ["Long"]}
    )
    in_long = await tools["get_dimension"]({"name": DEPTH, "configuration": "long"})
    here = await tools["get_dimension"]({"name": DEPTH})
    unknown = await tools["get_dimension"]({"name": DEPTH, "configuration": "Nope"})
    bad_set = await tools["set_dimension"](
        {"name": DEPTH, "value": 20, "configurations": ["Nope"]}
    )

    assert set_long["message"] == f"Set dimension {DEPTH} = 20.0 mm in Long"
    assert set_long["dimension_update"] == {
        "name": DEPTH,
        "old_value": 50.0,
        "new_value": 20.0,
        "units": "mm",
        "scope": "named",
        "values": {"Long": 20.0},
        "active": "Default",
    }
    assert (
        in_long["message"] == f"Dimension {DEPTH} = 20.0 mm in Long (active: Default)"
    )
    assert in_long["dimension"]["configuration"] == "Long"
    assert here["dimension"]["value"] == 50.0
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
    assert bad_set["status"] == "error" and bad_set["error_type"] == "not_found"
