"""Measure a cylindrical cavity in a fresh saved assembly at each scale."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import ExtrusionParameters
from tests.live.test_live_sw_exploded_views import _call, _tools
from tests.live.test_live_sw_static_simulation import _part_template


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("scale", "expected", "tolerance"), [(0, 50265.5, 1), (10, 66903.4, 5)]
)
async def test_cylindrical_cavity(scratch, tmp_path, scale, expected, tolerance):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    block = str(tmp_path / f"mold_block_{scale}.SLDPRT")
    core = str(tmp_path / f"mold_core_{scale}.SLDPRT")
    assembly = str(tmp_path / f"mold_{scale}.SLDASM")
    for path, depth in [(block, 60), (core, 40)]:
        assert (await adapter.create_part(template=_part_template())).is_success
        assert (await adapter.create_sketch("Top")).is_success
        if path == block:
            assert (await adapter.add_rectangle(-50, -50, 50, 50)).is_success
        else:
            assert (await adapter.add_circle(0, 0, 20)).is_success
        assert (await adapter.exit_sketch()).is_success
        assert (
            await adapter.create_extrusion(ExtrusionParameters(depth=depth))
        ).is_success
        scratch.written_files.append(path)
        assert (await adapter.save_file(path)).is_success

    assert (await adapter.create_assembly()).is_success
    scratch.written_files.append(assembly)
    assert (await adapter.save_file(assembly)).is_success
    # AddComponent4 aligns the bounding box centres at the insertion point.
    assert (await adapter.insert_component(block, 0, 0, 0)).is_success
    (mold,) = (await adapter.list_components()).data
    assert (await adapter.insert_component(core, 0, 0, 0)).is_success
    (cylinder,) = set((await adapter.list_components()).data) - {mold}
    assert (await adapter.save_file(assembly)).is_success
    result = await _call(
        tools["create_mold_cavity"],
        {
            "mold_component": mold,
            "core_components": [cylinder],
            "scale_percent": scale,
            "scale_about": "centroid",
        },
        f"Cylindrical cavity at {scale}%",
    )
    assert result["status"] == "success", result
    data = result["data"]
    assert data["feature"]
    assert data["mold_component"] == mold and data["core_components"] == [cylinder]
    assert data["volume_before_mm3"] == pytest.approx(600000, abs=1)
    assert data["volume_after_mm3"] == pytest.approx(600000 - expected, abs=tolerance)
    assert data["removed_mm3"] == pytest.approx(expected, abs=tolerance)
