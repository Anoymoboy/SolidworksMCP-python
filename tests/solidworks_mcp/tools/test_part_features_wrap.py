"""The add_wrap tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.part_features import (
    AddWrapInput,
    register_part_feature_tools,
)


def test_input_validates() -> None:
    wrap = AddWrapInput(face=[0, 20, 30], kind="Deboss", thickness_mm=2)
    assert (wrap.face, wrap.kind) == ([0.0, 20.0, 30.0], "deboss")
    for kwargs in (
        {"face": [0, 1], "kind": "emboss"},
        {"face": "face-1", "kind": "engrave"},
        {"face": "face-1", "thickness_mm": 0},
    ):
        with pytest.raises(ValueError):
            AddWrapInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_part_feature_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    none = await tools["add_wrap"]({"face": "face-1"})
    await mock_adapter.create_sketch("Top")
    await mock_adapter.add_rectangle(-5, -35, 5, -25)
    await mock_adapter.exit_sketch()

    emboss = await tools["add_wrap"]({"face": [0, 20, 30], "thickness_mm": 2})

    assert emboss["status"] == "success"
    assert emboss["message"].startswith("Wrapped Sketch")
    assert "(emboss): Wrap1 (+40.000 mm³)" in emboss["message"]
    assert none["status"] == "error" and none["error_type"] == "invalid_input"
