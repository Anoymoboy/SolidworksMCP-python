"""The shell, draft and rib tools on the mock adapter (add-part-features)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.part_features import (
    AddCosmeticThreadInput,
    AddDraftInput,
    AddHoleInput,
    AddRibInput,
    AddShellInput,
    CombineBodiesInput,
    PatternLinearInput,
    SplitBodyInput,
    register_part_feature_tools,
)


def test_inputs_validate() -> None:
    assert AddShellInput(thickness_mm=2).faces_to_remove == []
    assert AddDraftInput(faces=[[1, 2, 3]], neutral="Top Plane", angle_deg=5).faces == [
        [1.0, 2.0, 3.0]
    ]
    assert AddRibInput(thickness_mm=3, direction="Normal").direction == "normal"
    for model, kwargs in (
        (AddShellInput, {"thickness_mm": 0}),
        (AddDraftInput, {"faces": [], "neutral": "Top Plane", "angle_deg": 5}),
        (AddDraftInput, {"faces": ["pr1:a"], "neutral": "", "angle_deg": 5}),
        (AddDraftInput, {"faces": ["pr1:a"], "neutral": "Top Plane", "angle_deg": 90}),
        (AddRibInput, {"thickness_mm": 3, "direction": "up"}),
        (AddHoleInput, {"points": [[0, 0, 0]], "hole_type": "tapped", "size": "M7"}),
        (AddCosmeticThreadInput, {"edge": [0, 0], "size": "M6", "length_mm": 5}),
        (AddCosmeticThreadInput, {"edge": [0, 0, 0], "size": "M6", "length_mm": 0}),
        (
            PatternLinearInput,
            {"features": ["C"], "direction": "X", "count": 1, "spacing_mm": 5},
        ),
        (
            PatternLinearInput,
            {
                "features": ["C"],
                "direction": "X",
                "count": 2,
                "spacing_mm": 5,
                "count2": 2,
            },
        ),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    count = await register_part_feature_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 10, 10)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=10))

    shell = await tools["add_shell"]({"faces_to_remove": ["mock:0"], "thickness_mm": 1})
    draft = await tools["add_draft"](
        {"faces": ["mock:2"], "neutral": "Top Plane", "angle_deg": 5}
    )
    rib = await tools["add_rib"]({"thickness_mm": 3})
    thick = await tools["add_shell"]({"thickness_mm": 5})
    pattern = await tools["pattern_linear"](
        {
            "features": ["Shell1"],
            "direction": "Right Plane",
            "count": 3,
            "spacing_mm": 2,
        }
    )
    gone = await tools["pattern_linear"](
        {"features": ["Nope"], "direction": "Right Plane", "count": 3, "spacing_mm": 2}
    )

    hole = await tools["add_hole"](
        {"points": [[10, 5, 5]], "hole_type": "simple", "diameter_mm": 2}
    )
    spread = await tools["add_hole"](
        {"points": [[10, 5, 5], [5, 10, 5]], "hole_type": "simple", "diameter_mm": 2}
    )
    thread = await tools["add_cosmetic_thread"](
        {"edge": [10, 5, 5], "size": "M4", "length_mm": 5}
    )
    assert count == 13
    assert hole["message"].startswith("Made 1 Ø2.0 simple hole(s): Hole1")
    assert spread["status"] == "error" and spread["error_type"] == "invalid_input"
    assert thread["status"] == "error" and "circular edge" in thread["hint"]
    assert AddCosmeticThreadInput(edge=[0, 0, 0], size="m6", length_mm=5).size == "M6"
    assert (
        pattern["message"]
        == "Patterned Shell1 into 3 instances: LPattern1 (-20.000 mm³)"
    )
    assert gone["status"] == "error" and gone["error_type"] == "invalid_input"
    assert shell["message"] == "Shelled to 1.0 mm walls: Shell1 (-576.000 mm³)"
    assert "measured_change" in shell
    assert draft["message"].startswith(
        "Drafted 1 face(s) by 5.0°, material added: Draft1"
    )
    assert rib["message"].startswith("Added a 3.0 mm rib from ")
    assert thick["status"] == "error" and thick["error_type"] == "invalid_input"
    assert "thinner than half" in thick["hint"]


@pytest.mark.asyncio
async def test_cosmetic_thread_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_part_feature_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 10, 10)
    await mock_adapter.add_circle(5, 5, 2)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=10))

    thread = await tools["add_cosmetic_thread"](
        {"edge": [7, 5, 10], "size": "M4", "length_mm": 5}
    )

    assert thread["message"] == "Added cosmetic thread M4 5.0 mm long: Cosmetic Thread1"


@pytest.mark.asyncio
async def test_combine_and_split_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_part_feature_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    for x0, merge in ((0, True), (5, False)):
        await mock_adapter.create_sketch("Front")
        await mock_adapter.add_rectangle(x0, 0, x0 + 10, 10)
        await mock_adapter.exit_sketch()
        await mock_adapter.create_extrusion(
            ExtrusionParameters(depth=10, merge_result=merge)
        )

    split = await tools["split_body"]({"plane": "Right Plane"})
    combined = await tools["combine_bodies"](
        {"operation": "add", "bodies": [[0, 5, 5], [10, 5, 5]]}
    )
    none = await tools["combine_bodies"]({"operation": "common", "bodies": [[0, 5, 5]]})

    assert split["message"] == "Split with Right Plane: Split1, 3 body(ies)"
    assert combined["message"] == "Add: Combine1, 2 body(ies) left"
    assert none["status"] == "error" and none["error_type"] == "invalid_input"
    with pytest.raises(ValueError):
        SplitBodyInput(plane=" ")
    with pytest.raises(ValueError):
        CombineBodiesInput(operation="add", bodies=[[0, 0, 0]])


def test_bodies_text() -> None:
    from solidworks_mcp.tools.part_features import _bodies_text

    assert _bodies_text(
        {"bodies_after": [{"volume_mm3": 8000.0}, {"volume_mm3": 8000.0}]}
    ) == ("2 body(ies) (8000.0 mm³, 8000.0 mm³)")
