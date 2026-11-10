"""The simulation tools on the mock adapter (add-static-simulation)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.tools.simulation import (
    AddFixtureInput,
    AddLoadInput,
    CreateStudyInput,
    MeshStudyInput,
    register_simulation_tools,
)


async def _tools(mcp_server: Any) -> dict[str, Any]:
    return {t.name: t.fn for t in await mcp_server.list_tools()}


async def _block(adapter: Any) -> None:
    await adapter.create_part()
    await adapter.create_sketch("Front")
    await adapter.add_rectangle(0, 0, 10, 10)
    await adapter.exit_sketch()
    await adapter.create_extrusion(ExtrusionParameters(depth=10))


def test_inputs_validate() -> None:
    assert CreateStudyInput(name=" S ").name == "S"
    assert AddFixtureInput(faces=["mock:0", [0, 1, 2]]).faces == [
        "mock:0",
        [0.0, 1.0, 2.0],
    ]
    load = AddLoadInput(
        faces=["mock:0"], load_type="Pressure", value=2, direction="NORMAL"
    )
    assert (load.load_type, load.direction) == ("pressure", "normal")
    assert MeshStudyInput(quality="Draft").quality == "draft"
    for model, kwargs, fragment in (
        (CreateStudyInput, {"name": " "}, "study name"),
        (CreateStudyInput, {"name": "S", "study_type": "thermal"}, "study_type"),
        (AddFixtureInput, {"faces": []}, "non-empty"),
        (
            AddFixtureInput,
            {"faces": ["mock:0"], "fixture_type": "roller"},
            "fixture_type",
        ),
        (
            AddLoadInput,
            {"faces": ["mock:0"], "load_type": "force", "value": 0},
            "positive",
        ),
        (MeshStudyInput, {"element_size_mm": -1}, "element_size_mm"),
    ):
        with pytest.raises(ValueError, match=fragment):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_workflow_through_the_tools(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    assert await register_simulation_tools(mcp_server, mock_adapter, mock_config) == 8
    tools = await _tools(mcp_server)
    await _block(mock_adapter)

    created = await tools["create_study"]({"name": "Static 1"})
    assert created["message"] == "Created static study 'Static 1'"
    material = await tools["set_study_material"]({"material_name": "AISI 1020"})
    assert material["message"] == "Study 'Static 1' uses AISI 1020 (E = 200000.0 MPa)"
    fixed = await tools["add_fixture"]({"faces": ["mock:1"]})
    assert fixed["message"] == "Fixed 1 face(s) (plane)"
    pinned = await tools["add_fixture"](
        {"faces": ["mock:1"], "fixture_type": "immovable"}
    )
    assert pinned["message"] == "Made immovable 1 face(s) (plane)"
    assert pinned["data"]["name"] == "Immovable-2"
    load = await tools["add_load"](
        {"faces": ["mock:0"], "load_type": "force", "value": 1000}
    )
    assert load["message"] == "Added a 1000.0 N force on 1 face(s) (plane)"
    meshed = await tools["mesh_study"]()
    assert meshed["message"].startswith("Meshed ") and "(high)" in meshed["message"]
    listed = await tools["list_studies"]()
    assert listed["message"] == "1 study(ies); active: Static 1"
    run = await tools["run_study"]()
    assert run["message"].startswith("Solved 'Static 1' in ")
    assert "meshed with the defaults" not in run["message"]
    results = await tools["get_study_results"]()
    assert results["message"] == "Max displacement 0.0005 mm; max von Mises 10.0 MPa"
    assert "execution_time" in results


@pytest.mark.asyncio
async def test_defaults_mesh_and_errors(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)

    no_part = await tools["create_study"]({"name": "S"})
    assert no_part["status"] == "error" and "No active model" in no_part["message"]

    await _block(mock_adapter)
    await tools["create_study"]({"name": "S"})
    await tools["set_study_material"]({"material_name": "AISI 1020"})
    await tools["add_fixture"]({"faces": ["mock:1"]})
    await tools["add_load"]({"faces": ["mock:0"], "load_type": "pressure", "value": 10})
    run = await tools["run_study"]({"study": "S"})
    assert run["message"].endswith("(meshed with the defaults first)")

    bad = await tools["add_load"](
        {"faces": ["mock:0"], "load_type": "torque", "value": 1}
    )
    assert bad["status"] == "error" and bad["message"].startswith("Invalid input")
    unknown = await tools["get_study_results"]({"study": "Nope"})
    assert unknown["status"] == "error" and "studies: S" in unknown["message"]


@pytest.mark.asyncio
async def test_hints_and_levels(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    by_name = {t.name: t for t in await mcp_server.list_tools()}

    assert by_name["list_studies"].annotations.readOnlyHint is True
    assert by_name["get_study_results"].annotations.readOnlyHint is True
    assert by_name["add_load"].annotations.readOnlyHint is False
    for tool in by_name.values():
        assert "family:simulation" in tool.tags or "simulation" in str(tool.tags)
