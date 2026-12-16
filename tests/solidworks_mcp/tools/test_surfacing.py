"""The surfacing tools on the mock adapter (add-surfacing phase 1)."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.tools.surfacing import (
    CreateExtrudedSurfaceInput,
    CreateHelixInput,
    CreateLoftedSurfaceInput,
    register_surfacing_tools,
)


async def _tools(mcp_server) -> dict:  # noqa: ANN001
    return {t.name: t.fn for t in await mcp_server.list_tools()}


def test_inputs_validate() -> None:
    assert CreateExtrudedSurfaceInput(sketch_name="S", depth_mm=5).end_condition == (
        "blind"
    )
    for model, kwargs in (
        (CreateExtrudedSurfaceInput, {"sketch_name": "S", "depth_mm": 0}),
        (
            CreateExtrudedSurfaceInput,
            {"sketch_name": "S", "depth_mm": 5, "end_condition": "x"},
        ),
        (CreateLoftedSurfaceInput, {"profiles": ["S"]}),
        (CreateHelixInput, {"sketch_name": "S", "pitch_mm": -1}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_registers_thirty_one_tools(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    assert await register_surfacing_tools(mcp_server, mock_adapter, mock_config) == 31


@pytest.mark.asyncio
async def test_build_and_list(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_surfacing_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    for plane in ("Front", "Top"):
        await mock_adapter.create_sketch(plane)
        await mock_adapter.exit_sketch()

    built = {
        "create_extruded_surface": {"sketch_name": "Sketch1", "depth_mm": 50},
        "create_revolved_surface": {"sketch_name": "Sketch1"},
        "create_planar_surface": {"sketch_name": "Sketch1"},
        "create_swept_surface": {"profile": "Sketch1", "path": "Sketch2"},
        "create_lofted_surface": {"profiles": ["Sketch1", "Sketch2"]},
        "create_boundary_surface": {"direction1": ["Sketch1", "Sketch2"]},
        "create_curve_through_points": {"points_mm": [[0, 0, 0], [1, 2, 3]]},
        "create_projected_curve": {"sketch_name": "Sketch1", "onto_sketch": "Sketch2"},
        "create_composite_curve": {"sketch_names": ["Sketch1"]},
        "create_helix": {"sketch_name": "Sketch2", "pitch_mm": 5, "revolutions": 4},
    }
    messages = {}
    for name, args in built.items():
        result = await tools[name](args)
        assert result["status"] == "success", (name, result)
        messages[name] = result["message"]
    assert messages["create_extruded_surface"] == "Built Surface-Extrude1, 5000.0 mm²"
    assert messages["create_helix"] == "Built Helix/Spiral1"

    listed = await tools["list_surface_bodies"]()
    assert listed["message"] == "6 surface bodies, 21566.3706 mm²"


@pytest.mark.asyncio
async def test_errors_come_back_as_tool_errors(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_surfacing_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()

    result = await tools["create_extruded_surface"](
        {"sketch_name": "Sketch7", "depth_mm": 5}
    )
    assert result["status"] == "error"
    assert "No feature named 'Sketch7'" in result["message"]


@pytest.mark.asyncio
async def test_an_adapter_without_surfacing_says_so(mcp_server, mock_config) -> None:  # noqa: ANN001
    class _Bare(SolidWorksAdapter):
        """Only the abstract members, none of the surfacing ones."""

    for name in list(_Bare.__abstractmethods__):
        setattr(_Bare, name, lambda *a, **k: None)
    _Bare.__abstractmethods__ = frozenset()
    await register_surfacing_tools(mcp_server, _Bare({}), mock_config)
    tools = await _tools(mcp_server)

    result = await tools["list_surface_bodies"]()
    assert result["status"] == "error"
    assert "list_surface_bodies is not implemented" in result["message"]


@pytest.mark.asyncio
async def test_phase_2_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_surfacing_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    for plane in ("Front", "Top"):
        await mock_adapter.create_sketch(plane)
        await mock_adapter.exit_sketch()
    await tools["create_extruded_surface"]({"sketch_name": "Sketch1", "depth_mm": 20})
    await tools["create_planar_surface"]({"sketch_name": "Sketch2"})
    point = [0, 0, 0]

    calls = [
        ("trim_surface", {"pieces_mm": [point], "trim_tool": "Sketch1"}),
        ("untrim_surface", {"face_point_mm": point, "distance_pct": 10}),
        ("extend_surface", {"distance_mm": 5, "face_point_mm": point}),
        ("offset_surface", {"face_points_mm": [point], "distance_mm": 2}),
        ("create_filled_surface", {"edge_points_mm": [point]}),
        (
            "knit_surfaces",
            {"surface_names": ["Surface-Offset1", "Surface-Fill1"]},
        ),
        ("thicken_surface", {"surface_name": "Surface-Knit1", "thickness_mm": 1}),
    ]
    for name, args in calls:
        result = await tools[name](args)
        assert result["status"] == "success", (name, result)
    assert result["message"] == "Built Thicken1"
    assert result["data"]["solid_bodies"] == [
        {"name": "Thicken1", "volume_mm3": 2000.0}
    ]


@pytest.mark.asyncio
async def test_phase_3_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_surfacing_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.exit_sketch()
    await tools["create_extruded_surface"]({"sketch_name": "Sketch1", "depth_mm": 20})
    point = [0, 0, 0]
    calls = [
        (
            "add_surface_fillet",
            {"radius_mm": 5, "edge_points_mm": [point]},
        ),
        ("thicken_surface", {"surface_name": "Fillet1", "thickness_mm": 1}),
        ("move_face", {"face_points_mm": [point], "distance_mm": 1}),
        ("delete_face", {"face_points_mm": [point], "mode": "delete_and_fill"}),
        ("cut_with_surface", {"surface_name": "Sketch1"}),
    ]
    for name, args in calls:
        result = await tools[name](args)
        assert result["status"] == "success", (name, result)
    assert result["data"]["solid_bodies"] == [
        {"name": "SurfaceCut1", "volume_mm3": 1500.0}
    ]


@pytest.mark.asyncio
async def test_benchmark_gap_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_surfacing_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    for plane in ("Front", "Top"):
        await mock_adapter.create_sketch(plane)
        await mock_adapter.exit_sketch()
    swept = await tools["create_swept_surface"](
        {
            "profile": "Sketch1",
            "path": "Sketch2",
            "guide_edge_points_mm": [[0, 0, 0]],
            "orientation": "keep_normal_constant",
        }
    )
    assert swept["status"] == "success", swept
    fillet = await tools["add_surface_fillet"](
        {
            "radius_mm": 3,
            "edge_points_mm": [[0, 0, 0]],
            "profile": "curvature_continuous",
        }
    )
    assert fillet["status"] == "success", fillet
    edges = await tools["list_edges"]({"open_only": True, "samples": 2})
    assert edges["message"] == "4 of 4 edges"
    assert (await tools["list_edges"]())["status"] == "success"
    mirrored = await tools["mirror_surface"](
        {"surface_names": ["Fillet1"], "mirror_plane": "Front Plane"}
    )
    assert mirrored["message"].startswith("Built Mirror1")
    traced = await tools["trace_sketch_picture"]({"sketch_name": "Sketch1"})
    assert traced["status"] == "error" and "holds 0 picture" in traced["message"]


@pytest.mark.asyncio
async def test_trace_tool_reports_the_count(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    async def traced(*args):  # noqa: ANN002, ANN202
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"count": 7, "side": "bottom"}
        )

    mock_adapter.trace_sketch_picture = traced
    await register_surfacing_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    result = await tools["trace_sketch_picture"]({"sketch_name": "Sketch1"})
    assert result["message"] == "Traced 7 points along the picture's bottom"


@pytest.mark.asyncio
async def test_full_benchmark_tools_on_the_mock(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_surfacing_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")
    await mock_adapter.exit_sketch()

    sketch = await tools["get_sketch_geometry"]({"sketch_name": "Sketch1"})
    assert sketch["message"] == "0 segments in Sketch1"
    ruled = await tools["create_ruled_surface"](
        {
            "edge_points_mm": [[0, 0, 0]],
            "ruled_type": "tapered_to_vector",
            "distance_mm": 70,
            "reference_plane": "Front Plane",
            "angle_deg": 30,
            "flip": True,
        }
    )
    assert ruled["message"] == "Built Ruled Surface1, 700.0 mm²", ruled
    hole = await tools["delete_hole"]({"edge_points_mm": [[0, 0, 0]]})
    assert hole["message"].startswith("Built DeleteHole1"), hole
    cavity = await tools["measure_cavity_volume"]({"level_mm": 100})
    assert cavity["status"] == "error" and "Shell feature" in cavity["message"]


@pytest.mark.asyncio
async def test_cavity_tool_reports_both_volumes(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    async def measured(*args):  # noqa: ANN002, ANN202
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"below_mm3": 567914.93, "above_mm3": 85499.85},
        )

    mock_adapter.measure_cavity_volume = measured
    await register_surfacing_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    result = await tools["measure_cavity_volume"]({"level_mm": 119.2058})
    assert result["message"] == ("567914.93 mm³ below 119.2058 mm, 85499.85 mm³ above")


@pytest.mark.asyncio
async def test_fill_options_and_boundary_refusal_through_the_tools(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_surfacing_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    for plane in ("Front", "Top"):
        await mock_adapter.create_sketch(plane)
        await mock_adapter.exit_sketch()
    await mock_adapter.create_extruded_surface("Sketch1", 20)

    filled = await tools["create_filled_surface"](
        {
            "edge_points_mm": [[0, 0, 0]],
            "curvature_control": "tangent",
            "optimize_surface": True,
        }
    )
    assert filled["status"] == "error"
    assert "cannot be set through the SOLIDWORKS API" in filled["message"]
    blended = await tools["create_boundary_surface"](
        {"direction1": [[0, 0, 0], "Sketch1"]}
    )
    assert blended["status"] == "success", blended
    refused = await tools["create_boundary_surface"](
        {"direction1": ["Sketch1", "Sketch2"], "end_conditions": ["curvature_to_face"]}
    )
    assert refused["status"] == "error"
    assert "cannot be set through the SOLIDWORKS API" in refused["message"]


@pytest.mark.asyncio
async def test_boundary_solids(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_surfacing_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Top")
    await mock_adapter.exit_sketch()
    args = {"direction1": ["Sketch1"], "direction2": [[0, 0, 0]]}
    refused = await tools["create_boundary_cut"](args)
    assert refused["error_type"] == "invalid_input"
    assert "existing solid body" in refused["message"]
    boss = await tools["create_boundary_boss"](args)
    assert boss["data"]["volume_change_mm3"] == 1000
    assert boss["data"]["feature"] == "Boundary1"
    assert boss["data"]["new_surface_bodies"] == []
    cut = await tools["create_boundary_cut"](args)
    assert cut["data"]["volume_change_mm3"] == -500
    assert cut["data"]["feature"] == "Boundary-Cut1"
    assert cut["data"]["solid_bodies"][0]["volume_mm3"] == 500
    assert boss["data"]["solid_bodies"][0]["volume_mm3"] == 1000
