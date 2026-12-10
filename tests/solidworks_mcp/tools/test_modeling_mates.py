"""The list, edit and delete mate tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.modeling import (
    DeleteMateInput,
    EditMateInput,
    register_modeling_tools,
)


def test_inputs_validate() -> None:
    edit = EditMateInput(name=" Distance1 ", distance_mm=30)
    assert (edit.name, edit.distance_mm, edit.flip) == ("Distance1", 30, False)
    assert DeleteMateInput(name="Angle1").name == "Angle1"
    for model, kwargs in (
        (EditMateInput, {"name": "Distance1"}),
        (EditMateInput, {"name": "", "flip": True}),
        (EditMateInput, {"name": "D", "distance_mm": 1, "angle_deg": 2}),
        (DeleteMateInput, {"name": " "}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    await mock_adapter.insert_component("block.SLDPRT", 0, 0, 0)
    await mock_adapter.insert_component("block.SLDPRT", 0.05, 0, 0)
    a, b = (await mock_adapter.list_components()).data[:2]
    await mock_adapter.add_mate(
        a, b, "Front Plane", "Front Plane", "distance", distance=15
    )
    await mock_adapter.add_mate(a, b, "Right Plane", "Right Plane", "angle", angle=30)

    listed = await tools["list_mates"]()
    distance = await tools["edit_mate"]({"name": "Distance1", "distance_mm": 30})
    angle = await tools["edit_mate"]({"name": "Angle1", "angle_deg": 45, "flip": True})
    flipped = await tools["edit_mate"]({"name": "Distance1", "flip": True})
    deleted = await tools["delete_mate"]({"name": "Angle1"})
    unknown = await tools["delete_mate"]({"name": "Nope"})

    assert listed["message"] == "2 mate(s): Distance1 (distance), Angle1 (angle)"
    assert (
        distance["message"] == "Set Distance1 to 30.0 mm, flipped False; moved nothing"
    )
    assert angle["message"].startswith("Set Angle1 to 45.0°, flipped True")
    assert flipped["message"] == "Set Distance1 to 30.0 mm, flipped True; moved nothing"
    assert deleted["message"] == "Deleted Angle1; 1 mate(s) left"
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"


@pytest.mark.asyncio
async def test_a_coincident_flip_has_no_value(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    await mock_adapter.add_mate("a-1", "b-1", "Top Plane", "Top Plane", "coincident")

    flipped = await tools["edit_mate"]({"name": "Coincident1", "flip": True})

    assert flipped["message"] == (
        "Set Coincident1, alignment anti_aligned; moved nothing"
    )
