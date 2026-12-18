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
        distance["message"]
        == "Set Distance1 to 30.0 mm in every configuration, flipped False; "
        "moved nothing"
    )
    assert angle["message"].startswith(
        "Set Angle1 to 45.0° in every configuration, flipped True"
    )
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


@pytest.mark.asyncio
async def test_a_value_for_one_configuration(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    await mock_adapter.add_mate(
        "a-1", "b-1", "Front Plane", "Front Plane", "distance", distance=15
    )
    await mock_adapter.add_configuration("PoseB")

    this = await tools["edit_mate"](
        {"name": "Distance1", "distance_mm": 60, "configurations": "this"}
    )
    flip = await tools["edit_mate"](
        {"name": "Distance1", "flip": True, "configurations": ["PoseB"]}
    )

    assert this["message"] == (
        "Set Distance1 to 60.0 mm in PoseB, flipped False; moved nothing"
    )
    assert this["data"]["values"] == {"PoseB": 60.0}
    assert flip["status"] == "error" and flip["error_type"] == "invalid_input"


def test_limit_fields_pair_up() -> None:
    from solidworks_mcp.tools.modeling import AddMateInput

    base = {"component_a": "a-1", "component_b": "b-1"}
    assert AddMateInput(**base).limits() is None
    distance = {**base, "mate_type": "distance", "distance": 20}
    angle = {**base, "mate_type": "Angle", "angle": 20}
    assert AddMateInput(**distance, min_distance=10, max_distance=50).limits() == [
        10,
        50,
    ]
    assert AddMateInput(**angle, min_angle=5, max_angle=60).limits() == [5, 60]
    for extra, message in (
        ({"min_distance": 10}, "minimum and the maximum together"),
        ({"max_angle": 10}, "minimum and the maximum together"),
        ({"min_distance": 1, "max_distance": 2}, "distance or angle mate only"),
        (
            {"min_distance": 1, "max_distance": 2, "min_angle": 1, "max_angle": 2},
            "a distance or an angle, not both",
        ),
    ):
        with pytest.raises(ValueError, match=message):
            AddMateInput(**base, **extra)


@pytest.mark.asyncio
async def test_add_mate_tool_makes_limit_and_lock_mates(
    mcp_server,
    mock_adapter,
    mock_config,  # noqa: ANN001
) -> None:
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    await mock_adapter.insert_component("block.SLDPRT", 0, 0, 0)
    await mock_adapter.insert_component("block.SLDPRT", 0.05, 0, 0)
    a, b = (await mock_adapter.list_components()).data[:2]

    limit = await tools["add_mate"](
        {
            "component_a": a,
            "component_b": b,
            "mate_type": "angle",
            "angle": 30,
            "min_angle": 10,
            "max_angle": 60,
        }
    )
    lock = await tools["add_mate"](
        {"component_a": a, "component_b": b, "mate_type": "lock"}
    )
    outside = await tools["add_mate"](
        {
            "component_a": a,
            "component_b": b,
            "mate_type": "distance",
            "distance": 80,
            "min_distance": 10,
            "max_distance": 50,
        }
    )

    assert limit["message"] == f"Added limit angle mate between {a} and {b}"
    assert limit["mate"]["limits"] == {"min": 10.0, "max": 60.0}
    assert lock["message"] == f"Added lock mate between {a} and {b}"
    assert outside["status"] == "error" and "must lie between" in outside["message"]
    assert outside["error_type"] == "invalid_input"


@pytest.mark.asyncio
async def test_batch_and_scoped_mates(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools = {t.name: t.fn for t in await mcp_server.list_tools()}
    insert = tools["insert_components"]
    item = {"file_path": "block.sldprt", "x_mm": 17, "y_mm": -4, "z_mm": 2}
    for items in (
        [],
        [item] * 101,
        [{**item, "fixed": 1}],
        [{**item, "x_mm": float("inf")}],
        [{}],
    ):
        assert (await insert({"items": items}))["status"] == "error"
    assert not (await mock_adapter.insert_components([])).is_success
    assert not (await mock_adapter.insert_components([item])).is_success
    await mock_adapter.create_assembly()
    result = await insert(
        {
            "items": [
                {**item, "fixed": False},
                {**item, "configuration": "Long", "fixed": True},
            ]
        }
    )
    assert result["count"] == 2
    a, b = [row["name"] for row in result["inserted"]]
    assert result["inserted"][0]["position_mm"] == [17, -4, 2]
    axis = await tools["create_axis"](
        {"reference": "z", "through_mm": result["inserted"][0]["position_mm"]}
    )
    assert axis["axis"]["through_mm"] == [17, -4, 2]
    assert (await mock_adapter.get_component_transform(a)).data["fixed"] is False
    assert (await mock_adapter.get_component_transform(b)).data["fixed"] is True
    await mock_adapter.save_file("Wrist.SLDASM")
    await mock_adapter.create_assembly()
    partial = await insert(
        {
            "items": [
                {**item, "file_path": "Wrist.SLDASM"},
                {**item, "configuration": "missing"},
                item,
            ]
        }
    )
    assert partial["status"] == "error" and "kept" in partial["message"]
    assert partial["data"]["failed_item"] == 2 and partial["data"]["count"] == 1
    instance = partial["data"]["inserted"][0]["name"]
    assert (await mock_adapter.list_components()).data == [instance]
    scope = {"subassembly": instance}
    add = {"component_a": a, "component_b": b}
    assert (await tools["add_mate"]({**scope, **add, "component_b": "missing"}))[
        "status"
    ] == "error"
    created = await tools["add_mate"]({**scope, **add})
    assert created["mate"]["mated_in"] == "Wrist.SLDASM"
    assert (await tools["list_mates"]())["data"]["count"] == 0
    assert (await tools["list_mates"](scope))["data"]["mates"] == [
        created["mate"]["readback"]
    ]
    assert (await tools["delete_mate"]({**scope, "name": created["mate"]["name"]}))[
        "data"
    ]["count"] == 0
    for tool, args in (
        ("list_mates", {}),
        ("delete_mate", {"name": "x"}),
        ("add_mate", add),
    ):
        assert (await tools[tool]({**args, "subassembly": "missing"}))[
            "status"
        ] == "error"


@pytest.mark.asyncio
async def test_clearance_and_sweep_tools(
    mcp_server: Any, mock_adapter: Any, mock_config: Any
) -> None:
    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tools = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    for z in (0, 50):
        await mock_adapter.insert_component("block.SLDPRT", 0, 0, z)
    a, b = (await mock_adapter.list_components()).data
    await mock_adapter.add_mate(a, b, mate_type="distance", distance=30)
    measured = await tools["measure_clearance"]({"component_a": a, "component_b": [b]})
    assert measured["data"]["clearance_mm"] == 30
    args = {
        "name": "Distance1",
        "start": 30,
        "end": -10,
        "steps": 5,
        "clearance_pairs": [[a, b]],
    }
    swept = await tools["sweep_mate"](args)
    assert swept["data"]["first_collision"] == 0
    assert swept["data"]["restored_value"] == 30
    sliding = await tools["sweep_mate"]({**args, "count_contact": False})
    assert sliding["data"]["first_collision"] == -10  # touching is not a collision
    for steps in (1, 101, True, 2.5):
        error = await tools["sweep_mate"]({**args, "steps": steps})
        assert error["error_type"] == "invalid_input"
    error = await tools["measure_clearance"]({"component_a": a, "component_b": a})
    assert error["error_type"] == "invalid_input"
