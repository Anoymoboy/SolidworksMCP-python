"""The symmetry fixture and the torque through the simulation tools (mock adapter)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.simulation import (
    AddFixtureInput,
    AddLoadInput,
    AddMeshControlInput,
    ProbeStudyResultsInput,
    RemoveStudyItemInput,
    register_simulation_tools,
)


def test_inputs_take_symmetry_and_torque() -> None:
    assert AddFixtureInput(faces=["mock:1"], fixture_type="Symmetry").fixture_type == (
        "symmetry"
    )
    torque = AddLoadInput(faces=["mock:6"], load_type="Torque", value=5, axis=" A1 ")
    assert (torque.load_type, torque.axis) == ("torque", "A1")
    for bad in (
        {"faces": ["mock:6"], "load_type": "torque", "value": 5, "direction": "Top"},
        {"faces": ["mock:0"], "load_type": "force", "value": 5, "axis": "A1"},
        {"faces": ["mock:6"], "load_type": "torque", "value": 5, "axis": " "},
    ):
        with pytest.raises(ValueError):
            AddLoadInput(**bad)


@pytest.mark.asyncio
async def test_symmetry_and_torque_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 10, 10)
    await mock_adapter.add_circle(5, 5, 2)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=10))
    await tools["create_study"]({"name": "S"})

    sym = await tools["add_fixture"]({"faces": ["mock:1"], "fixture_type": "symmetry"})
    torque = await tools["add_load"](
        {"faces": ["mock:6"], "load_type": "torque", "value": 25}
    )
    named = await tools["add_load"](
        {"faces": ["mock:6"], "load_type": "torque", "value": 5, "axis": "Axis1"}
    )
    flat = await tools["add_load"](
        {"faces": ["mock:0"], "load_type": "torque", "value": 5}
    )

    assert sym["message"].startswith("Put a symmetry fixture on")
    assert torque["message"].endswith("about a new reference axis Axis1")
    assert torque["data"]["units"] == "N·m"
    assert named["message"].endswith("about reference axis Axis1")
    assert flat["status"] == "error" and flat["error_type"] == "invalid_input"
    assert "takes the cylindrical faces" in flat["hint"]


@pytest.mark.asyncio
async def test_list_and_remove_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 10, 10)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=10))
    await tools["create_study"]({"name": "S"})
    await tools["set_study_material"]({"material_name": "AISI 1020"})

    empty = await tools["list_study_setup"]()
    await tools["add_fixture"]({"faces": ["mock:1"]})
    await tools["add_load"]({"faces": ["mock:0"], "load_type": "force", "value": 10})
    await tools["add_load"]({"faces": ["mock:0"], "load_type": "force", "value": 10})
    listed = await tools["list_study_setup"]({"study": "S"})
    removed = await tools["remove_study_item"]({"name": "Force-1"})
    await tools["run_study"]({})
    stale = await tools["remove_study_item"]({"name": "Force-2"})
    unknown = await tools["remove_study_item"]({"name": "Force-9"})

    assert empty["message"] == "Study 'S' holds nothing"
    assert listed["message"] == "Study 'S' holds 1 fixture, 2 load"
    assert removed["message"] == "Removed load 'Force-1'"
    assert stale["message"].endswith("results are stale - call run_study again")
    assert unknown["status"] == "error" and unknown["error_type"] == "invalid_input"
    assert "list_study_setup" in unknown["hint"]
    with pytest.raises(ValueError):
        RemoveStudyItemInput(name=" ")


@pytest.mark.asyncio
async def test_mesh_control_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 10, 10)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=10))
    await tools["create_study"]({"name": "S"})

    faces = await tools["add_mesh_control"](
        {"faces": ["mock:0"], "element_size_mm": 0.5}
    )
    edges = await tools["add_mesh_control"](
        {"edges": [[0, 0, 5]], "element_size_mm": 0.25, "ratio": 2}
    )
    big = await tools["add_mesh_control"]({"faces": ["mock:0"], "element_size_mm": 5})
    meshed = await tools["mesh_study"]()

    assert faces["message"].startswith(
        "Added Control-1: 0.5 mm elements, ratio 1.5, on 1 face(s)"
    )
    assert edges["message"].startswith(
        "Added Control-2: 0.25 mm elements, ratio 2.0, on 1 edge(s)"
    )
    assert big["status"] == "error" and big["error_type"] == "invalid_input"
    assert "global element size" in big["hint"]
    assert len(meshed["data"]["mesh_controls"]) == 2
    with pytest.raises(ValueError):
        AddMeshControlInput(element_size_mm=1)


@pytest.mark.asyncio
async def test_probe_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(0, 0, 10, 10)
    await mock_adapter.exit_sketch()
    await mock_adapter.create_extrusion(ExtrusionParameters(depth=10))
    await tools["create_study"]({"name": "S"})
    await tools["set_study_material"]({"material_name": "AISI 1020"})
    await tools["add_fixture"]({"faces": ["mock:1"]})
    await tools["add_load"]({"faces": ["mock:0"], "load_type": "force", "value": 1000})
    await tools["run_study"]({})

    one = await tools["probe_study_results"]({"points": [[10, 5, 5]]})
    two = await tools["probe_study_results"]({"points": [[10, 5, 5], [5, 5, 5]]})
    off = await tools["probe_study_results"]({"points": [[500, 500, 500]]})

    assert one["message"].startswith("Read 1 point(s): ")
    assert one["message"].endswith("MPa at node 1")
    assert two["message"] == "Read 2 point(s)"
    assert off["status"] == "error" and off["error_type"] == "invalid_input"
    assert "within 1 mm of the meshed body" in off["hint"]
    with pytest.raises(ValueError):
        ProbeStudyResultsInput(points=[])
