"""The exploded view tools across views and configurations, on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.configurations import register_configuration_tools
from solidworks_mcp.tools.modeling import SetExplodedInput, register_modeling_tools


def test_view_is_optional() -> None:
    assert SetExplodedInput(exploded=True).view is None
    assert SetExplodedInput(exploded=True, view="Exploded View2").view == (
        "Exploded View2"
    )


@pytest.mark.asyncio
async def test_two_views_two_configurations(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    await register_configuration_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    await mock_adapter.insert_component("block.SLDPRT", 0, 0, 0)
    b = (await mock_adapter.list_components()).data[0]

    await tools["add_explode_step"]({"components": [b], "axis": "x", "distance_mm": 30})
    added = await tools["add_exploded_view"]()
    config = await tools["add_configuration"]({"name": "Spread"})
    shown = await tools["set_exploded"]({"exploded": True, "view": "Exploded View1"})
    unknown = await tools["set_exploded"]({"exploded": True, "view": "Nope"})

    assert (
        added["message"] == "Added Exploded View2: no steps; exploded (Exploded View2)"
    )
    assert config["status"] == "success"
    assert shown["data"]["configuration"] == "Default"
    assert shown["message"].endswith("exploded (Exploded View1)")
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
