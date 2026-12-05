"""The design table tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.design_tables import (
    CreateDesignTableInput,
    EditDesignTableInput,
    register_design_table_tools,
)

DEPTH = "D1@Boss-Extrude1"


def test_inputs_validate() -> None:
    made = CreateDesignTableInput(
        parameters=[f" {DEPTH} "], rows=[{"configuration": "A", "values": [10]}]
    )
    assert made.parameters == [DEPTH] and made.rows[0]["values"] == [10.0]
    assert EditDesignTableInput(cells={"A": {DEPTH: 1}}).cells == {"A": {DEPTH: 1.0}}
    assert (
        EditDesignTableInput(add_rows=[{"configuration": "B", "values": [2]}]).cells
        is None
    )
    for model, kwargs in (
        (CreateDesignTableInput, {"parameters": [], "rows": []}),
        (
            CreateDesignTableInput,
            {"parameters": [DEPTH], "rows": [{"configuration": "A", "values": []}]},
        ),
        (EditDesignTableInput, {}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    count = await register_design_table_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    empty = await tools["read_design_table"]()
    made = await tools["create_design_table"](
        {"parameters": [DEPTH], "rows": [{"configuration": "A", "values": [10]}]}
    )
    read = await tools["read_design_table"]()
    edited = await tools["edit_design_table"]({"cells": {"A": {DEPTH: 15}}})
    deleted = await tools["delete_design_table"]()
    again = await tools["delete_design_table"]()

    assert count == 4
    assert empty["message"] == "The part has no design table"
    assert made["message"] == "Design table made: A: D1 10 mm"
    assert read["message"] == f"Design table: 1 row(s) of {DEPTH}"
    assert edited["message"] == "Design table changed: A: D1 15 mm"
    assert deleted["message"].startswith("Design table deleted; configurations kept:")
    assert again["status"] == "error" and again["error_type"] == "invalid_input"
