"""The fatigue tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.simulation import (
    AddFatigueEventInput,
    register_simulation_tools,
)


def test_input_validates() -> None:
    made = AddFatigueEventInput(static_study="Static", cycles=10, loading="Zero Based")
    assert made.loading == "zero_based"
    for kwargs in (
        {"static_study": "Static", "cycles": 0},
        {"static_study": "Static", "cycles": 10, "loading": "ratio"},
        {"static_study": "Static", "cycles": 10, "strength_reduction_factor": 2},
    ):
        with pytest.raises(ValueError):
            AddFatigueEventInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 20, 10)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=100))

    await tools["create_study"]({"name": "Static"})
    await tools["create_study"]({"name": "Fat", "study_type": "fatigue"})
    made = await tools["add_fatigue_event"]({"static_study": "Static", "cycles": 50000})
    await tools["run_study"]({})
    read = await tools["get_study_results"]({})

    assert (
        made["message"] == "Added Event-1: 50000 cycles fully reversed of study Static"
    )
    assert read["message"] == (
        "Life 100000.0 cycles at the worst node; damage up to 50.0 %"
    )
