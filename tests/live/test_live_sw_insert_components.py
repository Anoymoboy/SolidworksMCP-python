"""Verify batch origins on real SolidWorks with an offset block."""

from __future__ import annotations

import pytest

from tests.live.test_live_sw_run_gaps import _ok, _tools
from tests.live.test_live_sw_static_simulation import _part_template


async def _block(scratch, path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.save_file(str(path))).is_success
    scratch.written_files.append(str(path))
    return str(path)


@pytest.mark.asyncio
async def test_four_origins(scratch, tmp_path):
    adapter = scratch.adapter
    part = await _block(scratch, tmp_path / "batch_block.SLDPRT")
    assert (await adapter.create_assembly()).is_success
    tools = await _tools(adapter)
    points = [[10, 5, 2], [70, 0, -4], [-50, 60, 3], [13, 120, 40]]
    items = [{"file_path": part, "x_mm": x, "y_mm": y, "z_mm": z} for x, y, z in points]
    items[0]["fixed"] = False
    items[1].update(fixed=True, configuration="Default")
    result = await _ok(tools["insert_components"], {"items": items}, "four blocks")
    assert result["count"] == 4
    names = (await adapter.list_components()).data
    assert len(names) == 4 and set(names) == {r["name"] for r in result["inserted"]}
    for row, point, item in zip(result["inserted"], points, items, strict=True):
        assert row["file_path"] == part
        assert row["position_mm"] == pytest.approx(point, abs=0.01)
        actual = (await adapter.get_component_transform(row["name"])).data
        assert actual["origin_mm"] == pytest.approx(point, abs=0.01)
        if "fixed" in item:
            assert actual["fixed"] is item["fixed"]
